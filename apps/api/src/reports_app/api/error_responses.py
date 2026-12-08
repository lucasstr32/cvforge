"""Builds every error answer as {code, message, correlation_id}.

An AppError becomes its code and catalog message. Any other exception becomes INTERNAL. Its own
text can hold document content or personal data, so only its type name and the correlation ID
are logged, and the answer has neither.

Unknown exceptions are caught in a middleware, not with `add_exception_handler(Exception)`:
Starlette re-raises the exception after that handler runs, and the server then logs the
traceback with the exception's text.
"""

import logging
from collections.abc import Mapping
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from reports_app.errors import MESSAGES, AppError, ErrorCode, invalid_input

logger = logging.getLogger(__name__)

CORRELATION_HEADER = "X-Correlation-ID"


def correlation_id(headers: Mapping[str, str]) -> str:
    """The caller's ID when it is a UUID, otherwise a new one. Anything else could be any text."""
    given = headers.get(CORRELATION_HEADER, "")
    try:
        return str(UUID(given))
    except ValueError:
        return str(uuid4())


def error_response(
    code: ErrorCode,
    status_code: int,
    correlation: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    message = MESSAGES[code].replace("{correlation_id}", correlation)
    body = {"code": code, "message": message, "correlation_id": correlation}
    return JSONResponse(status_code=status_code, content=body, headers=headers)


def app_error_response(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    headers = dict(exc.headers)
    if exc.code == ErrorCode.UNAUTHENTICATED:
        headers["WWW-Authenticate"] = "Bearer"
    return error_response(exc.code, exc.status_code, correlation_id(request.headers), headers)


def validation_error_response(request: Request, exc: Exception) -> JSONResponse:
    # FastAPI's own body echoes the input, which can be personal data. Return the code only.
    return app_error_response(request, invalid_input())


class UnhandledErrorMiddleware:
    """Turns an exception no handler took into INTERNAL, without its text."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def send_and_note(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_and_note)
        except Exception as exc:
            correlation = correlation_id(Headers(scope=scope))
            logger.error(
                "unhandled_error error_type=%s correlation_id=%s",
                type(exc).__name__,
                correlation,
            )
            if started:
                return  # part of the answer is already sent; the client sees it cut short
            response = error_response(ErrorCode.INTERNAL, 500, correlation)
            await response(scope, receive, send)
