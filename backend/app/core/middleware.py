"""ASGI middleware for X-Request-ID correlation and structured HTTP logging."""

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import reset_request_id, set_request_id

REQUEST_ID_HEADER = "X-Request-ID"
MAX_REQUEST_ID_LENGTH = 128
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")

logger = logging.getLogger(__name__)


def resolve_request_id(raw_value: str | None) -> str:
    """Validate an incoming X-Request-ID or generate a fresh UUID4."""
    if raw_value is not None:
        candidate = raw_value.strip()
        if (
            candidate
            and len(candidate) <= MAX_REQUEST_ID_LENGTH
            and _SAFE_REQUEST_ID_RE.fullmatch(candidate)
        ):
            return candidate
    return str(uuid.uuid4())


class RequestIDMiddleware:
    """Pure ASGI middleware that binds X-Request-ID and logs completed HTTP requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming_request_id = Headers(scope=scope).get(REQUEST_ID_HEADER.lower())
        request_id = resolve_request_id(incoming_request_id)
        start_time = time.perf_counter()

        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        state["request_start_time"] = start_time

        token = set_request_id(request_id)
        status_code: int | None = None

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = int(message["status"])
                headers = MutableHeaders(scope=message)
                headers[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            if status_code is not None:
                duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
                method = scope.get("method", "UNKNOWN")
                path = scope.get("path", "")
                level = (
                    logging.ERROR
                    if status_code >= 500
                    else logging.WARNING
                    if status_code >= 400
                    else logging.INFO
                )
                logger.log(
                    level,
                    "HTTP request completed",
                    extra={
                        "request_id": request_id,
                        "method": method,
                        "path": path,
                        "status_code": status_code,
                        "duration_ms": duration_ms,
                    },
                )
            reset_request_id(token)


class AuthNoStoreMiddleware:
    """Pure ASGI middleware enforcing Cache-Control: no-store on ALL auth responses (N-2).

    Applied at the ASGI layer so centrally generated error responses (401, 403, 422, 429,
    500, 503) as well as 200 OK responses under `/api/v1/auth/*` always carry no-store headers.
    """

    def __init__(self, app: ASGIApp, *, auth_prefix: str = "/api/v1/auth") -> None:
        self.app = app
        self._auth_prefix = auth_prefix.rstrip("/")
        self._auth_prefix_slash = f"{self._auth_prefix}/"

    def _is_auth_path(self, path: str) -> bool:
        return path == self._auth_prefix or path.startswith(self._auth_prefix_slash)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self._is_auth_path(scope.get("path", "")):
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["Pragma"] = "no-cache"
            await send(message)

        await self.app(scope, receive, send_wrapper)
