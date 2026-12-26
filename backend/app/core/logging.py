"""Structured logging configuration and request-context correlation."""

import json
import logging
import sys
from contextvars import ContextVar, Token
from datetime import UTC, datetime
from typing import Any, Literal

DEFAULT_REQUEST_ID = "-"
STRUCTURED_EXTRA_KEYS = ("method", "path", "status_code", "duration_ms", "error_code")
_MANAGED_HANDLER_ATTR = "_silverline_managed"

_request_id_ctx: ContextVar[str] = ContextVar("request_id", default=DEFAULT_REQUEST_ID)


def get_request_id() -> str:
    """Return the active request ID from the current execution context."""
    return _request_id_ctx.get()


def set_request_id(request_id: str) -> Token[str]:
    """Bind a request ID to the current execution context."""
    return _request_id_ctx.set(request_id)


def reset_request_id(token: Token[str]) -> None:
    """Restore the previous request ID context using the returned token."""
    _request_id_ctx.reset(token)


class RequestContextFilter(logging.Filter):
    """Attach the active request ID to log records when not explicitly provided."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "request_id", None):
            record.request_id = get_request_id()
        return True


class JsonLogFormatter(logging.Formatter):
    """Emit single-line JSON logs suitable for staging and production aggregation."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(
                timespec="milliseconds"
            ),
            "level": record.levelname,
            "logger": record.name,
            "request_id": getattr(record, "request_id", get_request_id()),
            "message": record.getMessage(),
        }
        for key in STRUCTURED_EXTRA_KEYS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


class StructuredTextFormatter(logging.Formatter):
    """Emit human-readable structured logs with request ID correlation."""

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=UTC).isoformat(
            timespec="milliseconds"
        )
        request_id = getattr(record, "request_id", get_request_id())
        base = (
            f"{timestamp} | {record.levelname:<8} | {record.name} | "
            f"req={request_id} | {record.getMessage()}"
        )
        extras = [
            f"{key}={value}"
            for key in STRUCTURED_EXTRA_KEYS
            if (value := getattr(record, key, None)) is not None
        ]
        if extras:
            base = f"{base} | {' '.join(extras)}"
        if record.exc_info:
            base = f"{base}\n{self.formatException(record.exc_info)}"
        return base


def _resolve_log_level(debug: bool, log_level: str | None) -> int:
    if log_level is not None:
        resolved = logging.getLevelName(log_level.upper())
        if isinstance(resolved, int):
            return resolved
    return logging.DEBUG if debug else logging.INFO


def configure_logging(
    debug: bool = False,
    log_level: str | None = None,
    log_format: Literal["text", "json"] = "text",
) -> None:
    """Configure root logging with structured output without breaking test log capture."""
    level = _resolve_log_level(debug=debug, log_level=log_level)
    root_logger = logging.getLogger()

    for existing in list(root_logger.handlers):
        if getattr(existing, _MANAGED_HANDLER_ATTR, False) or (
            type(existing) is logging.StreamHandler
        ):
            root_logger.removeHandler(existing)

    handler = logging.StreamHandler(sys.stdout)
    setattr(handler, _MANAGED_HANDLER_ATTR, True)
    handler.addFilter(RequestContextFilter())
    handler.setFormatter(JsonLogFormatter() if log_format == "json" else StructuredTextFormatter())

    root_logger.setLevel(level)
    root_logger.handlers.insert(0, handler)
