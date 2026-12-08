"""A cap on the whole request body, not only on each file.

One ASGI middleware, so no route can forget it. It checks `Content-Length` first, then counts
the bytes as they arrive, because a client can leave the header out or send more than it says.
Over the cap, the caller gets 413 `REQUEST_TOO_LARGE` and nothing else.
"""

from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from reports_app.api.error_responses import correlation_id, error_response
from reports_app.errors import ErrorCode

# 10 files of 2 MB each, plus 1 MB for the multipart framing.
MAX_BODY_BYTES = 21 * 1024 * 1024


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            await self._refuse(scope, receive, send)
            return

        received = 0

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise _BodyTooLarge
            return message

        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except _BodyTooLarge:
            if started:
                raise  # too late to change the answer; the connection ends
            await self._refuse(scope, receive, send)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        correlation = correlation_id(Headers(scope=scope))
        response = error_response(ErrorCode.REQUEST_TOO_LARGE, 413, correlation)
        await response(scope, receive, send)
