"""Centralized FastAPI exception handlers that fail closed without leaking internals."""

import logging
import time
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.utils import is_body_allowed_for_status_code
from sqlalchemy.exc import (
    DisconnectionError,
    InterfaceError,
    OperationalError,
)
from sqlalchemy.exc import (
    TimeoutError as SQLAlchemyTimeoutError,
)
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import DEFAULT_REQUEST_ID
from app.core.middleware import REQUEST_ID_HEADER

logger = logging.getLogger(__name__)

_DB_CONNECTION_SQLSTATE_PREFIXES = ("08", "57P")
_DB_CONNECTION_SQLSTATES = {"53300"}


class AppError(Exception):
    """Base domain/application error with safe public metadata."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str = "APP_ERROR",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.headers = headers


class BadRequestError(AppError):
    """HTTP 400 application error for invalid client requests."""

    def __init__(
        self,
        message: str = "Bad request.",
        code: str = "BAD_REQUEST",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            code=code,
            headers=headers,
        )


class UnauthorizedError(AppError):
    """HTTP 401 application error for missing, invalid, or expired authentication."""

    def __init__(
        self,
        message: str = "Authentication required.",
        code: str = "AUTHENTICATION_REQUIRED",
        headers: dict[str, str] | None = None,
    ) -> None:
        merged_headers = {"WWW-Authenticate": "Bearer"}
        if headers:
            merged_headers.update(headers)
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            code=code,
            headers=merged_headers,
        )


class ForbiddenError(AppError):
    """HTTP 403 application error for authenticated users lacking permission."""

    def __init__(
        self,
        message: str = "You do not have permission to perform this action.",
        code: str = "FORBIDDEN",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code=code,
            headers=headers,
        )


class NotFoundError(AppError):
    """HTTP 404 application error for missing resources."""

    def __init__(
        self,
        message: str = "Resource not found.",
        code: str = "NOT_FOUND",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_404_NOT_FOUND,
            code=code,
            headers=headers,
        )


class ConflictError(AppError):
    """HTTP 409 application error for state or uniqueness conflicts."""

    def __init__(
        self,
        message: str = "Resource conflict.",
        code: str = "CONFLICT",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_409_CONFLICT,
            code=code,
            headers=headers,
        )


class UnprocessableEntityError(AppError):
    """HTTP 422 application error for semantically invalid requests."""

    def __init__(
        self,
        message: str = "Request could not be processed.",
        code: str = "UNPROCESSABLE_ENTITY",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            code=code,
            headers=headers,
        )


class BusinessRuleError(UnprocessableEntityError):
    """HTTP 422 application error for domain business-rule violations."""

    def __init__(
        self,
        message: str = "Business rule violation.",
        code: str = "BUSINESS_RULE_VIOLATION",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            code=code,
            headers=headers,
        )


class TooManyRequestsError(AppError):
    """HTTP 429 application error for throttled/rate-limited requests."""

    def __init__(
        self,
        message: str = "Too many requests. Please try again later.",
        code: str = "RATE_LIMIT_EXCEEDED",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            code=code,
            headers=headers,
        )


class ServiceUnavailableError(AppError):
    """HTTP 503 application error for temporarily unavailable dependencies."""

    def __init__(
        self,
        message: str = "Service temporarily unavailable.",
        code: str = "SERVICE_UNAVAILABLE",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code=code,
            headers=headers,
        )


def _default_http_detail(status_code: int) -> str:
    try:
        return HTTPStatus(status_code).phrase
    except ValueError:
        return "Request failed."


def is_database_connection_error(exc: OperationalError) -> bool:
    """Return True when an OperationalError indicates database connectivity failure."""
    if getattr(exc, "connection_invalidated", False):
        return True

    orig = getattr(exc, "orig", None)
    if orig is not None and type(orig).__name__ == "PipelineAborted":
        return False

    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate is None:
        return True

    if isinstance(sqlstate, str):
        return (
            sqlstate.startswith(_DB_CONNECTION_SQLSTATE_PREFIXES)
            or sqlstate in _DB_CONNECTION_SQLSTATES
        )
    return False


def _build_database_unavailable_response(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    orig = getattr(exc, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    sqlstate_suffix = f", sqlstate={sqlstate}" if isinstance(sqlstate, str) and sqlstate else ""
    logger.error(
        "Database connectivity error (%s%s) while processing %s %s",
        type(exc).__name__,
        sqlstate_suffix,
        request.method,
        request.url.path,
        extra={
            "method": request.method,
            "path": request.url.path,
            "status_code": status.HTTP_503_SERVICE_UNAVAILABLE,
            "error_code": "DATABASE_UNAVAILABLE",
        },
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={
            "detail": "Database service is temporarily unavailable.",
            "code": "DATABASE_UNAVAILABLE",
        },
    )


def sanitize_validation_errors(errors: Sequence[Any]) -> list[dict[str, Any]]:
    """Return JSON-safe validation errors without raw inputs, exception ctx, or doc URLs."""
    sanitized: list[dict[str, Any]] = []
    for error in errors:
        if not isinstance(error, Mapping):
            continue

        raw_loc = error.get("loc", ())
        loc = (
            [part if isinstance(part, (str, int)) else str(part) for part in raw_loc]
            if isinstance(raw_loc, (list, tuple))
            else []
        )

        raw_msg = str(error.get("msg", "Invalid value.")).strip()
        if raw_msg.startswith("Value error, "):
            cleaned_msg = raw_msg.removeprefix("Value error, ").strip()
            msg = cleaned_msg or "Invalid value."
        else:
            msg = raw_msg or "Invalid value."

        error_type = str(error.get("type", "value_error")).strip() or "value_error"
        sanitized.append({"loc": loc, "msg": msg, "type": error_type})

    return sanitized


def register_exception_handlers(app: FastAPI) -> None:
    """Attach safe, consistent exception handlers to the FastAPI application."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        level = logging.ERROR if exc.status_code >= 500 else logging.WARNING
        logger.log(
            level,
            "Application error: %s",
            exc.code,
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": exc.status_code,
                "error_code": exc.code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "code": exc.code},
            headers=exc.headers,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request,
        exc: StarletteHTTPException,
    ) -> Response:
        if not is_body_allowed_for_status_code(exc.status_code):
            return Response(status_code=exc.status_code, headers=exc.headers)

        detail = (
            exc.detail.strip()
            if isinstance(exc.detail, str) and exc.detail.strip()
            else _default_http_detail(exc.status_code)
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": detail, "code": f"HTTP_{exc.status_code}"},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        sanitized_errors = sanitize_validation_errors(exc.errors())
        logger.warning(
            "Request validation failed (%d errors)",
            len(sanitized_errors),
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": status.HTTP_422_UNPROCESSABLE_CONTENT,
                "error_code": "VALIDATION_ERROR",
            },
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": "Request validation failed.",
                "code": "VALIDATION_ERROR",
                "errors": sanitized_errors,
            },
        )

    @app.exception_handler(OperationalError)
    async def handle_operational_error(
        request: Request,
        exc: OperationalError,
    ) -> JSONResponse:
        if is_database_connection_error(exc):
            return _build_database_unavailable_response(request, exc)
        # Re-raise non-connection OperationalError so ServerErrorMiddleware handles it once.
        raise exc

    async def handle_database_unavailable_error(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        return _build_database_unavailable_response(request, exc)

    app.add_exception_handler(InterfaceError, handle_database_unavailable_error)
    app.add_exception_handler(DisconnectionError, handle_database_unavailable_error)
    app.add_exception_handler(SQLAlchemyTimeoutError, handle_database_unavailable_error)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        start_time = getattr(request.state, "request_start_time", None)
        duration_ms = (
            round((time.perf_counter() - start_time) * 1000, 2)
            if isinstance(start_time, (int, float))
            else None
        )

        extra: dict[str, Any] = {
            "request_id": request_id
            if isinstance(request_id, str) and request_id
            else DEFAULT_REQUEST_ID,
            "method": request.method,
            "path": request.url.path,
            "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
            "error_code": "INTERNAL_SERVER_ERROR",
        }
        if duration_ms is not None:
            extra["duration_ms"] = duration_ms

        logger.exception(
            "Unhandled error while processing %s %s",
            request.method,
            request.url.path,
            extra=extra,
        )

        headers = (
            {REQUEST_ID_HEADER: request_id} if isinstance(request_id, str) and request_id else None
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "detail": "An unexpected internal error occurred.",
                "code": "INTERNAL_SERVER_ERROR",
            },
            headers=headers,
        )
