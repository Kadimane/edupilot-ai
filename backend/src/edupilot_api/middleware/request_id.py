"""Request ID middleware implemented as a context-safe ASGI wrapper."""

import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from edupilot_api.logging_config import request_id_context

ASGIMessage = dict[str, Any]
ASGIReceive = Callable[[], Awaitable[ASGIMessage]]
ASGISend = Callable[[ASGIMessage], Awaitable[None]]
ASGIApp = Callable[[dict[str, Any], ASGIReceive, ASGISend], Awaitable[None]]

REQUEST_ID_HEADER = b"x-request-id"
REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,128}\Z")


class RequestIdMiddleware:
    """Propagate a safe incoming request ID or generate a new one."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: ASGIReceive,
        send: ASGISend,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = self._get_request_id(scope.get("headers", []))
        token = request_id_context.set(request_id)

        async def send_with_request_id(message: ASGIMessage) -> None:
            if message["type"] == "http.response.start":
                headers = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != REQUEST_ID_HEADER
                ]
                headers.append((REQUEST_ID_HEADER, request_id.encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        finally:
            request_id_context.reset(token)

    @staticmethod
    def _get_request_id(headers: list[tuple[bytes, bytes]]) -> str:
        for name, value in headers:
            if name.lower() == REQUEST_ID_HEADER:
                try:
                    candidate = value.decode("ascii")
                except UnicodeDecodeError:
                    break
                if REQUEST_ID_PATTERN.fullmatch(candidate):
                    return candidate
                break
        return str(uuid.uuid4())
