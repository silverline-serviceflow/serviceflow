"""Tests for centralized exception handlers, header preservation, and 422 sanitization."""

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    BadRequestError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    UnprocessableEntityError,
)
from app.main import create_application


class _SamplePayload(BaseModel):
    secret_code: str
    quantity: int

    @field_validator("secret_code")
    @classmethod
    def validate_secret_code(cls, value: str) -> str:
        if len(value) < 6:
            raise ValueError("secret_code must be at least 6 characters.")
        return value


def _build_error_test_app(test_settings: Settings) -> FastAPI:
    app = create_application(settings=test_settings)

    @app.get("/test/app-error")
    def trigger_app_error() -> None:
        raise AppError(
            "Custom domain failure.",
            status_code=418,
            code="CUSTOM_DOMAIN_ERROR",
            headers={"X-Domain-Header": "preserved"},
        )

    @app.get("/test/bad-request")
    def trigger_bad_request() -> None:
        raise BadRequestError("Invalid filter value.")

    @app.get("/test/not-found")
    def trigger_not_found() -> None:
        raise NotFoundError("Job card was not found.")

    @app.get("/test/conflict")
    def trigger_conflict() -> None:
        raise ConflictError("Duplicate serial number.")

    @app.get("/test/unprocessable")
    def trigger_unprocessable() -> None:
        raise UnprocessableEntityError("Transition is not permitted.")

    @app.get("/test/service-unavailable")
    def trigger_service_unavailable() -> None:
        raise ServiceUnavailableError(headers={"Retry-After": "30"})

    @app.get("/test/http-headers")
    def trigger_http_with_headers() -> None:
        raise HTTPException(
            status_code=401,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer", "X-Custom-Info": "kept"},
        )

    @app.get("/test/http-rate-limit")
    def trigger_rate_limit() -> None:
        raise HTTPException(
            status_code=429,
            detail="Too many requests.",
            headers={"Retry-After": "60"},
        )

    @app.get("/test/http-non-string-detail")
    def trigger_non_string_detail() -> None:
        raise HTTPException(
            status_code=400,
            detail={"internal_sql": "SELECT * FROM secret_table"},
        )

    @app.post("/test/validate")
    def trigger_validation(payload: _SamplePayload) -> dict[str, object]:
        return {"ok": True, "quantity": payload.quantity}

    @app.get("/test/unhandled")
    def trigger_unhandled() -> None:
        raise RuntimeError("sensitive_db_password_leak")

    return app


@pytest.mark.parametrize(
    ("path", "expected_status", "expected_code", "expected_detail", "expected_headers"),
    [
        (
            "/test/app-error",
            418,
            "CUSTOM_DOMAIN_ERROR",
            "Custom domain failure.",
            {"x-domain-header": "preserved"},
        ),
        ("/test/bad-request", 400, "BAD_REQUEST", "Invalid filter value.", {}),
        ("/test/not-found", 404, "NOT_FOUND", "Job card was not found.", {}),
        ("/test/conflict", 409, "CONFLICT", "Duplicate serial number.", {}),
        (
            "/test/unprocessable",
            422,
            "UNPROCESSABLE_ENTITY",
            "Transition is not permitted.",
            {},
        ),
        (
            "/test/service-unavailable",
            503,
            "SERVICE_UNAVAILABLE",
            "Service temporarily unavailable.",
            {"retry-after": "30"},
        ),
    ],
)
def test_app_error_hierarchy_preserves_contract_and_headers(
    test_settings: Settings,
    path: str,
    expected_status: int,
    expected_code: str,
    expected_detail: str,
    expected_headers: dict[str, str],
) -> None:
    app = _build_error_test_app(test_settings)
    with TestClient(app) as client:
        response = client.get(path)

    assert response.status_code == expected_status
    assert response.json() == {"detail": expected_detail, "code": expected_code}
    assert response.headers.get("x-request-id")
    for header_name, header_value in expected_headers.items():
        assert response.headers.get(header_name) == header_value


def test_http_exception_preserves_custom_and_standard_headers(test_settings: Settings) -> None:
    app = _build_error_test_app(test_settings)
    with TestClient(app) as client:
        auth_response = client.get("/test/http-headers")
        assert auth_response.status_code == 401
        assert auth_response.json() == {
            "detail": "Authentication required.",
            "code": "HTTP_401",
        }
        assert auth_response.headers.get("www-authenticate") == "Bearer"
        assert auth_response.headers.get("x-custom-info") == "kept"

        rate_response = client.get("/test/http-rate-limit")
        assert rate_response.status_code == 429
        assert rate_response.headers.get("retry-after") == "60"

        # Starlette automatically emits 405 with an Allow header.
        method_not_allowed = client.post("/health/live")
        assert method_not_allowed.status_code == 405
        assert method_not_allowed.json() == {
            "detail": "Method Not Allowed",
            "code": "HTTP_405",
        }
        assert "GET" in (method_not_allowed.headers.get("allow") or "")


def test_http_exception_non_string_detail_fails_closed(test_settings: Settings) -> None:
    app = _build_error_test_app(test_settings)
    with TestClient(app) as client:
        response = client.get("/test/http-non-string-detail")

    assert response.status_code == 400
    assert response.json() == {"detail": "Bad Request", "code": "HTTP_400"}
    assert "secret_table" not in response.text


def test_validation_error_sanitizes_input_ctx_url_and_handles_value_error(
    test_settings: Settings,
) -> None:
    app = _build_error_test_app(test_settings)
    with TestClient(app) as client:
        response = client.post(
            "/test/validate",
            json={"secret_code": "s3cr!", "quantity": "not_an_int"},
        )

    assert response.status_code == 422
    payload = response.json()
    assert payload["detail"] == "Request validation failed."
    assert payload["code"] == "VALIDATION_ERROR"
    assert isinstance(payload["errors"], list)
    assert len(payload["errors"]) == 2
    assert "s3cr!" not in response.text
    assert "not_an_int" not in response.text
    assert "errors.pydantic.dev" not in response.text

    for error_item in payload["errors"]:
        assert set(error_item.keys()) == {"loc", "msg", "type"}

    messages_by_loc = {tuple(item["loc"]): item["msg"] for item in payload["errors"]}
    assert messages_by_loc[("body", "secret_code")] == "secret_code must be at least 6 characters."


def test_validation_error_handles_malformed_json_bytes_safely(test_settings: Settings) -> None:
    app = _build_error_test_app(test_settings)
    with TestClient(app) as client:
        response = client.post(
            "/test/validate",
            content=b'{"secret_code": "top_secret_raw_bytes",',
            headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 422
    payload = response.json()
    assert payload["detail"] == "Request validation failed."
    assert payload["code"] == "VALIDATION_ERROR"
    assert "top_secret_raw_bytes" not in response.text
    assert all(set(item.keys()) == {"loc", "msg", "type"} for item in payload["errors"])


def test_unhandled_exception_fails_closed_with_request_id(test_settings: Settings) -> None:
    app = _build_error_test_app(test_settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/test/unhandled", headers={"X-Request-ID": "req-500-trace"})

    assert response.status_code == 500
    assert response.json() == {
        "detail": "An unexpected internal error occurred.",
        "code": "INTERNAL_SERVER_ERROR",
    }
    assert "sensitive_db_password_leak" not in response.text
    assert response.headers.get("x-request-id") == "req-500-trace"
