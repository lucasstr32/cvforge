"""The outermost middleware: one correlation ID per request, and one `request` log line.

It settles the ID first and writes it back into the request headers, so every later reader
(error answers, body limit) gets the same ID. The ID is echoed in the answer and bound to every
log line of the request. The line carries the route template, never the raw path or query
string, because those can hold user text.
"""

import logging
import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from reports_app.api.error_responses import CORRELATION_HEADER, correlation_id
from reports_app.observability.logging import bind_log_context, clear_log_context

logger = logging.getLogger("reports_app.request")


class RequestLogMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        correlation = correlation_id(Headers(scope=scope))
        headers = [(k, v) for k, v in scope["headers"] if k.lower() != b"x-correlation-id"]
        headers.append((CORRELATION_HEADER.lower().encode(), correlation.encode()))
        scope["headers"] = headers
        bind_log_context(correlation_id=correlation)

        status = 500  # what the client gets if nothing was sent

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[CORRELATION_HEADER] = correlation
            await send(message)

        started = time.perf_counter()
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            route = scope.get("route")
            logger.info(
                "request",
                extra={
                    "event": "request",
                    "method": scope["method"],
                    "route": getattr(route, "path", "unmatched"),
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                },
            )
            clear_log_context()
