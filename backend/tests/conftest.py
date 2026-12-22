"""Shared pytest fixtures for the FastAPI backend test suite."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_application


@pytest.fixture()
def test_settings() -> Settings:
    """Provide isolated test settings without depending on a local .env file."""
    return Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (Test)",
        app_env="test",
        debug=False,
        database_url="postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
        cors_origins=["http://localhost:3000"],
    )


@pytest.fixture()
def client(test_settings: Settings) -> Iterator[TestClient]:
    """Return a TestClient bound to a freshly configured FastAPI app."""
    app = create_application(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
