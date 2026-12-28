"""API tests for parts catalogue management."""

import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.session import get_db_session
from app.models import domain  # noqa: F401
from tests.conftest import TEST_STAFF_PASSWORD


@pytest.fixture()
def db_session() -> Iterator[Session]:
    """Create an isolated SQLite database for parts API tests."""
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def register_sqlite_functions(dbapi_connection, _connection_record):
        dbapi_connection.create_function(
            "gen_random_uuid",
            0,
            lambda: uuid.uuid4().hex,
        )

    Base.metadata.create_all(engine)

    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    try:
        with factory() as session:
            yield session
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def parts_api_client(
    client: TestClient,
    db_session: Session,
) -> TestClient:
    """Provide an API client connected to the isolated parts database."""

    def override_db_session():
        yield db_session

    client.app.dependency_overrides[get_db_session] = override_db_session
    return client


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    """Authenticate a staff user and return the bearer token header."""
    response = client.post(
        "/api/v1/auth/login",
        json={
            "username": username,
            "password": TEST_STAFF_PASSWORD,
        },
    )
    assert response.status_code == 200

    return {
        "Authorization": f"Bearer {response.json()['access_token']}",
    }


def test_manager_can_create_part(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
) -> None:
    headers = _auth_header(parts_api_client, "manager.user")

    response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": "brk-001",
            "part_name": "Brake Pad",
            "description": "Front brake pad",
            "unit_of_measure": "pcs",
            "reorder_level": "5.000",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["sku"] == "BRK-001"
    assert body["part_name"] == "Brake Pad"
    assert body["unit_of_measure"] == "PCS"
    assert Decimal(body["reorder_level"]) == Decimal("5.000")


def test_manager_can_retrieve_part_details(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
) -> None:
    headers = _auth_header(parts_api_client, "manager.user")

    create_response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": "BRK-002",
            "part_name": "Brake Disc",
            "unit_of_measure": "PCS",
            "reorder_level": "2.000",
        },
    )
    assert create_response.status_code == 201

    part_id = create_response.json()["part_id"]

    response = parts_api_client.get(
        f"/api/v1/parts/{part_id}",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["sku"] == "BRK-002"


def test_manager_can_update_part(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
) -> None:
    headers = _auth_header(parts_api_client, "manager.user")

    create_response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": "BRK-003",
            "part_name": "Brake Cable",
            "unit_of_measure": "PCS",
            "reorder_level": "3.000",
        },
    )
    assert create_response.status_code == 201

    part_id = create_response.json()["part_id"]

    response = parts_api_client.patch(
        f"/api/v1/parts/{part_id}",
        headers=headers,
        json={"part_name": "Updated Brake Cable"},
    )

    assert response.status_code == 200
    assert response.json()["part_name"] == "Updated Brake Cable"


def test_duplicate_sku_returns_conflict(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
) -> None:
    headers = _auth_header(parts_api_client, "manager.user")

    payload = {
        "sku": "DUP-001",
        "part_name": "Test Part",
        "unit_of_measure": "PCS",
        "reorder_level": "1.000",
    }

    first_response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json=payload,
    )
    assert first_response.status_code == 201

    second_response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json=payload,
    )

    assert second_response.status_code == 409
    assert second_response.json()["code"] == "DUPLICATE_PART_SKU"


def test_technician_cannot_create_part(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
) -> None:
    headers = _auth_header(parts_api_client, "tech.user")

    response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": "BRK-004",
            "part_name": "Test Part",
            "unit_of_measure": "PCS",
            "reorder_level": "1.000",
        },
    )

    assert response.status_code == 403


def test_manager_can_list_parts(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
) -> None:
    headers = _auth_header(parts_api_client, "manager.user")

    parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": "LIST-001",
            "part_name": "Engine Oil",
            "unit_of_measure": "L",
            "reorder_level": "5.000",
        },
    )

    response = parts_api_client.get(
        "/api/v1/parts",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["sku"] == "LIST-001"


@pytest.mark.parametrize(
    "field",
    ["sku", "part_name", "unit_of_measure", "reorder_level", "is_active"],
)
def test_update_part_rejects_null_required_fields(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
    field: str,
) -> None:
    headers = _auth_header(parts_api_client, "manager.user")

    create_response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": "NULL-001",
            "part_name": "Test Part",
            "unit_of_measure": "PCS",
            "reorder_level": "1.000",
        },
    )
    assert create_response.status_code == 201

    part_id = create_response.json()["part_id"]

    response = parts_api_client.patch(
        f"/api/v1/parts/{part_id}",
        headers=headers,
        json={field: None},
    )

    assert response.status_code == 422


def test_update_part_allows_clearing_description(
    parts_api_client: TestClient,
    seeded_staff_users: dict,
) -> None:
    headers = _auth_header(parts_api_client, "manager.user")

    create_response = parts_api_client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": "NULL-002",
            "part_name": "Test Part",
            "description": "Old description",
            "unit_of_measure": "PCS",
            "reorder_level": "1.000",
        },
    )
    assert create_response.status_code == 201

    part_id = create_response.json()["part_id"]

    response = parts_api_client.patch(
        f"/api/v1/parts/{part_id}",
        headers=headers,
        json={"description": None},
    )

    assert response.status_code == 200
    assert response.json()["description"] is None
