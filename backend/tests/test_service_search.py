"""Request/job search and service history tests (M4-08). Database tests need PostgreSQL."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.rbac import StaffRole
from tests.conftest import sign_in

CUSTOMERS = "/api/v1/customers"
REQUESTS = "/api/v1/service-requests"


def post(client: TestClient, url: str, body: dict) -> dict:
    response = client.post(url, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def ids(client: TestClient, url: str, key: str, **params: object) -> list[str]:
    response = client.get(url, params=params)
    assert response.status_code == 200, response.text
    assert response.json()["total"] == len(response.json()["items"])
    return [item[key] for item in response.json()["items"]]


@pytest.fixture()
def manager(db_client: TestClient) -> TestClient:
    sign_in(db_client, StaffRole.MANAGER)
    return db_client


@pytest.fixture()
def intake(manager: TestClient) -> Callable[..., dict]:
    """Record a customer, their device and a request."""

    def _intake(name: str, phone: str, serial: str, category: str = "MOBILE_REPAIR") -> dict:
        customer = post(manager, CUSTOMERS, {"full_name": name, "phone_primary": phone})
        url = f"{CUSTOMERS}/{customer['customer_id']}/devices"
        device = post(manager, url, {"device_type": "Phone", "serial_imei": serial})
        return new_request(manager, customer["customer_id"], device["device_id"], category)

    return _intake


def new_request(
    client: TestClient,
    customer_id: str,
    device_id: str | None,
    category: str = "MOBILE_REPAIR",
) -> dict:
    body = {
        "customer_id": customer_id,
        "device_id": device_id,
        "service_category": category,
        "request_channel": "PHONE",
        "reported_issue": "Not working",
    }
    return post(client, REQUESTS, body)


# --- Service requests ---


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("service_category=TV", 422),
        ("search=%00", 400),
        ("date_from=today", 422),
        ("date_from=2026-02-01&date_to=2026-01-01", 400),
    ],
)
def test_request_filters_are_validated(staff: TestClient, query: str, status: int) -> None:
    assert staff.get(f"{REQUESTS}?{query}").status_code == status


def test_request_search_and_filters(manager: TestClient, intake: Callable[..., dict]) -> None:
    first = intake("Alpha_One", "0770000001", "SN-100")
    second = intake("Beta Two", "0770000002", "352099001761481", "DTV_REPAIR")
    without_device = new_request(manager, second["customer_id"], None)

    def found(**params: object) -> list[str]:
        return ids(manager, REQUESTS, "request_id", **params)

    a, b, c = (item["request_id"] for item in (first, second, without_device))
    assert found() == [c, b, a]
    assert found(search="alpha") == [a]
    assert found(search="a_o") == [a]
    assert found(search="%") == []
    assert found(search="+94770000002") == [c, b]
    assert found(search="sn-10") == [a]
    assert found(search="35-209900") == [b]
    assert found(search=second["request_number"].lower()) == [b]
    assert found(service_category="DTV_REPAIR") == [b]
    # Filters are combined, not alternatives.
    assert found(search="beta", service_category="MOBILE_REPAIR") == [c]
    assert found(search="alpha", request_status="CONVERTED") == []


def test_request_date_range_is_inclusive(
    manager: TestClient, intake: Callable[..., dict], engine: Engine
) -> None:
    times = ("2026-01-31T23:59:59Z", "2026-02-01T00:00:00Z", "2026-02-02T23:59:59Z")
    created = []
    for number, requested_at in enumerate(times):
        request = intake(f"Customer {number}", f"077000000{number}", f"SN{number}")
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE service_request SET requested_at = :at WHERE request_id = :id"),
                {"at": requested_at, "id": request["request_id"]},
            )
        created.append(request["request_id"])

    def found(**params: str) -> list[str]:
        return ids(manager, REQUESTS, "request_id", **params)

    assert found(date_from="2026-02-01", date_to="2026-02-02") == [created[2], created[1]]
    assert found(date_to="2026-01-31") == [created[0]]
    assert found(date_from="2026-02-03") == []
