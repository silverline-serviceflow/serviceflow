"""Tests for RequestIDMiddleware, CORS X-Request-ID exposure, and structured logging."""

import json
import logging
import uuid

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import (
    DEFAULT_REQUEST_ID,
    JsonLogFormatter,
    StructuredTextFormatter,
    configure_logging,
    get_request_id,
)
from app.main import create_application


def test_request_id_generated_on_responses_and_preflight(client: TestClient) -> None:
    live_response = client.get("/health/live")
    live_id = live_response.headers.get("x-request-id")
    assert live_id is not None
    uuid.UUID(live_id)

    not_found_response = client.get("/does-not-exist")
    not_found_id = not_found_response.headers.get("x-request-id")
    assert not_found_response.status_code == 404
    assert not_found_id is not None
    uuid.UUID(not_found_id)
    assert not_found_id != live_id

    preflight_response = client.options(
        "/api/v1/",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Request-ID",
        },
    )
    assert preflight_response.status_code == 200
    assert preflight_response.headers.get("x-request-id") is not None
    allow_headers = (preflight_response.headers.get("access-control-allow-headers") or "").lower()
    assert "x-request-id" in allow_headers

    cors_get = client.get("/api/v1/", headers={"Origin": "http://localhost:3000"})
    expose_headers = (cors_get.headers.get("access-control-expose-headers") or "").lower()
    assert "x-request-id" in expose_headers


def test_valid_incoming_request_id_is_propagated_and_context_resets(
    test_settings: Settings,
) -> None:
    app = create_application(settings=test_settings)
    observed: list[tuple[str, str]] = []

    @app.get("/test/req-id")
    def inspect_request_id(request: Request) -> dict[str, str]:
        observed.append((request.state.request_id, get_request_id()))
        return {"request_id": request.state.request_id}

    with TestClient(app) as client:
        first = client.get("/test/req-id", headers={"X-Request-ID": "trace-abc_123.45"})
        second = client.get("/test/req-id")

    assert first.status_code == 200
    assert first.headers["x-request-id"] == "trace-abc_123.45"
    assert first.json() == {"request_id": "trace-abc_123.45"}
    assert observed[0] == ("trace-abc_123.45", "trace-abc_123.45")

    assert second.status_code == 200
    second_id = second.headers["x-request-id"]
    uuid.UUID(second_id)
    assert second_id != "trace-abc_123.45"
    assert observed[1] == (second_id, second_id)
    assert get_request_id() == DEFAULT_REQUEST_ID


@pytest.mark.parametrize(
    "unsafe_header",
    [
        "",
        "   ",
        "bad id with spaces",
        "inject\r\nforged: true",
        'quote"header',
        "a" * 129,
    ],
)
def test_unsafe_incoming_request_id_is_replaced_with_uuid(
    client: TestClient,
    unsafe_header: str,
) -> None:
    response = client.get("/health/live", headers={"X-Request-ID": unsafe_header})
    returned = response.headers.get("x-request-id")
    assert returned is not None
    assert returned != unsafe_header
    uuid.UUID(returned)


def test_json_and_text_log_formatters_output_structured_fields() -> None:
    json_formatter = JsonLogFormatter()
    text_formatter = StructuredTextFormatter()

    record = logging.LogRecord(
        name="app.core.middleware",
        level=logging.INFO,
        pathname=__file__,
        lineno=10,
        msg="HTTP request completed",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-json-1"
    record.method = "GET"
    record.path = "/health/live"
    record.status_code = 200
    record.duration_ms = 1.25

    json_line = json_formatter.format(record)
    parsed = json.loads(json_line)
    assert parsed["level"] == "INFO"
    assert parsed["logger"] == "app.core.middleware"
    assert parsed["request_id"] == "req-json-1"
    assert parsed["message"] == "HTTP request completed"
    assert parsed["method"] == "GET"
    assert parsed["path"] == "/health/live"
    assert parsed["status_code"] == 200
    assert parsed["duration_ms"] == 1.25
    assert "timestamp" in parsed

    text_line = text_formatter.format(record)
    assert "req=req-json-1" in text_line
    assert "HTTP request completed" in text_line
    assert "method=GET" in text_line
    assert "status_code=200" in text_line


def test_json_log_formatter_includes_exception_traceback() -> None:
    json_formatter = JsonLogFormatter()
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        exc_info = sys.exc_info()

    record = logging.LogRecord(
        name="app.core.exceptions",
        level=logging.ERROR,
        pathname=__file__,
        lineno=20,
        msg="Unhandled error",
        args=(),
        exc_info=exc_info,
    )
    record.request_id = "req-err-1"

    parsed = json.loads(json_formatter.format(record))
    assert parsed["request_id"] == "req-err-1"
    assert "ValueError: boom" in parsed["exception"]


def test_unhandled_500_logs_once_with_traceback_and_request_id(
    test_settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_application(settings=test_settings)

    @app.get("/test/crash")
    def crash_route() -> None:
        raise RuntimeError("unexpected boom")

    caplog.set_level(logging.INFO)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/test/crash", headers={"X-Request-ID": "req-single-500"})

    assert response.status_code == 500
    assert response.headers.get("x-request-id") == "req-single-500"

    middleware_logs = [r for r in caplog.records if r.name == "app.core.middleware"]
    exception_logs = [r for r in caplog.records if r.name == "app.core.exceptions"]
    assert middleware_logs == []
    assert len(exception_logs) == 1
    assert getattr(exception_logs[0], "request_id", None) == "req-single-500"
    assert getattr(exception_logs[0], "status_code", None) == 500
    assert getattr(exception_logs[0], "duration_ms", None) is not None
    assert exception_logs[0].exc_info is not None


def test_configure_logging_does_not_duplicate_handlers() -> None:
    configure_logging(debug=False, log_level="INFO", log_format="text")
    configure_logging(debug=True, log_level="DEBUG", log_format="json")

    managed_handlers = [
        handler
        for handler in logging.getLogger().handlers
        if getattr(handler, "_silverline_managed", False)
    ]
    assert len(managed_handlers) == 1
    assert isinstance(managed_handlers[0].formatter, JsonLogFormatter)
    assert logging.getLogger().level == logging.DEBUG
