"""Foundation tests for application startup, health probes, API info, and CORS."""

import pytest
from fastapi.testclient import TestClient

from app.api.v1.endpoints import health as health_endpoint


def test_app_starts_and_exposes_openapi(client: TestClient) -> None:
    response = client.get("/openapi.json")
    assert response.status_code == 200
    payload = response.json()
    assert payload["info"]["title"] == "Silverline ServiceFlow API (Test)"
    assert "/health/live" in payload["paths"]
    assert "/health/ready" in payload["paths"]
    assert "/api/v1/" in payload["paths"]


def test_health_live_succeeds_without_database(client: TestClient) -> None:
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "Silverline ServiceFlow API (Test)",
    }


def test_api_v1_root_returns_metadata(client: TestClient) -> None:
    response = client.get("/api/v1/")
    assert response.status_code == 200
    assert response.json() == {
        "name": "Silverline ServiceFlow API (Test)",
        "version": "0.1.0",
        "api_version": "v1",
        "status": "ok",
        "environment": "test",
    }


def test_health_ready_returns_200_when_database_available(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health_endpoint, "check_database_connectivity", lambda: True)

    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "connected"}


def test_health_ready_returns_503_safely_when_database_unavailable(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(health_endpoint, "check_database_connectivity", lambda: False)

    response = client.get("/health/ready")
    assert response.status_code == 503
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["database"] == "unavailable"
    assert "message" in payload
    assert "test_pass" not in response.text
    assert "postgresql" not in response.text.lower()


def test_cors_allows_configured_frontend_origin(client: TestClient) -> None:
    response = client.options(
        "/api/v1/",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    assert response.headers.get("access-control-allow-credentials") == "true"


def test_cors_rejects_unconfigured_origin(client: TestClient) -> None:
    response = client.options(
        "/api/v1/",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.headers.get("access-control-allow-origin") is None
