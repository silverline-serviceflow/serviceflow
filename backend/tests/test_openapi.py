"""Tests for environment-aware OpenAPI / Swagger / ReDoc exposure."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_application


def _client_for(settings: Settings) -> TestClient:
    app = create_application(settings=settings)
    app.dependency_overrides[get_settings] = lambda: settings
    return TestClient(app)


@pytest.mark.parametrize("env_name", ["development", "test"])
def test_openapi_docs_enabled_by_default_in_development_and_test(env_name: str) -> None:
    settings = Settings(
        _env_file=None,
        app_env=env_name,  # type: ignore[arg-type]
        debug=False,
        database_url="postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
        cors_origins=["http://localhost:3000"],
    )
    with _client_for(settings) as client:
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200
        assert client.get("/redoc").status_code == 200


def test_openapi_docs_disabled_in_production_while_routes_remain_active() -> None:
    settings = Settings(
        _env_file=None,
        app_env="production",
        debug=False,
        database_url="postgresql+psycopg://prod_user:Str0ngProdPass!@db.internal:5432/silverline",
        cors_origins=["https://app.silverline.lk"],
        jwt_secret_key="ProdStrongSecretKey_8c4a2f1e9b7d6053_Silverline2026!",
        token_revocation_backend="redis",
        token_revocation_redis_url="rediss://redis.internal:6379/0",
    )
    with _client_for(settings) as client:
        for path in ("/openapi.json", "/docs", "/redoc"):
            response = client.get(path)
            assert response.status_code == 404
            assert response.json() == {"detail": "Not Found", "code": "HTTP_404"}
            assert response.headers.get("x-request-id")

        assert client.get("/health/live").status_code == 200
        assert client.get("/api/v1/").status_code == 200


def test_staging_disables_docs_by_default_and_allows_explicit_override() -> None:
    staging_default = Settings(
        _env_file=None,
        app_env="staging",
        debug=False,
        database_url="postgresql+psycopg://staging:StgStr0ngDbPass!2026@db.internal:5432/silverline_staging",
        cors_origins=["https://staging.silverline.lk"],
        jwt_secret_key="StagingStrongKey_7f6e5d4c3b2a1098_Silverline2026!",
        token_revocation_backend="redis",
        token_revocation_redis_url="rediss://redis.staging.internal:6379/0",
    )
    with _client_for(staging_default) as client:
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404

    staging_enabled = Settings(
        _env_file=None,
        app_env="staging",
        debug=False,
        enable_docs=True,
        database_url="postgresql+psycopg://staging:StgStr0ngDbPass!2026@db.internal:5432/silverline_staging",
        cors_origins=["https://staging.silverline.lk"],
        jwt_secret_key="StagingStrongKey_7f6e5d4c3b2a1098_Silverline2026!",
        token_revocation_backend="redis",
        token_revocation_redis_url="rediss://redis.staging.internal:6379/0",
    )
    with _client_for(staging_enabled) as client:
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200
        assert client.get("/redoc").status_code == 200


def test_development_can_explicitly_disable_docs() -> None:
    settings = Settings(
        _env_file=None,
        app_env="development",
        debug=True,
        enable_docs=False,
        database_url="postgresql+psycopg://dev:dev@localhost:5432/silverline",
        cors_origins=["http://localhost:3000"],
    )
    with _client_for(settings) as client:
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/docs").status_code == 404
        assert client.get("/redoc").status_code == 404
