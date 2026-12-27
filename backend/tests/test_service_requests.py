"""Service request tests (M4-03). Database tests need PostgreSQL (see README)."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.core.rbac import StaffRole
from tests.conftest import USER_ID, new_customer, sign_in

CUSTOMERS = "/api/v1/customers"
URL = "/api/v1/service-requests"
VALID = {
    "customer_id": str(uuid4()),
    "service_category": "MOBILE_REPAIR",
    "request_channel": "WALK_IN",
    "reported_issue": "Cracked screen",
}

ENDPOINTS = [
    ("POST", URL),
    ("GET", URL),
    ("GET", f"{URL}/{uuid4()}"),
    ("GET", f"{URL}/{uuid4()}/status"),
    ("GET", f"{CUSTOMERS}/{uuid4()}/service-requests"),
]


@pytest.fixture()
def customer_id(db_client: TestClient) -> str:
    return new_customer(db_client, "0770000001")


@pytest.fixture()
def create(db_client: TestClient, customer_id: str) -> Callable[..., dict]:
    def _create(**fields: object) -> dict:
        response = db_client.post(URL, json=VALID | {"customer_id": customer_id} | fields)
        assert response.status_code == 201, response.text
        return response.json()

    return _create


def new_device(client: TestClient, customer_id: str) -> str:
    response = client.post(f"{CUSTOMERS}/{customer_id}/devices", json={"device_type": "Phone"})
    assert response.status_code == 201, response.text
    return response.json()["device_id"]


# --- Authorization and validation (no database needed) ---


@pytest.mark.parametrize(("method", "url"), ENDPOINTS)
def test_only_authorized_staff_can_access_requests(
    client: TestClient, method: str, url: str
) -> None:
    assert client.request(method, url, json=VALID).status_code == 401
    sign_in(client, StaffRole.TECHNICIAN)
    assert client.request(method, url, json=VALID).status_code == 403


@pytest.mark.parametrize("missing", list(VALID))
def test_create_requires_mandatory_details(staff: TestClient, missing: str) -> None:
    body = {key: value for key, value in VALID.items() if key != missing}
    assert staff.post(URL, json=body).status_code == 422


@pytest.mark.parametrize(
    "fields",
    [
        {"service_category": "TV_REPAIR"},
        {"request_channel": "WEBSITE"},
        {"reported_issue": "  "},
        {"reported_issue": "x" * 4001},
        {"service_address": "x" * 501},
        {"device_id": "not-a-uuid"},
        # Set by the server, never by the caller.
        {"created_by_user_id": str(uuid4())},
        {"request_status": "CONVERTED"},
        {"request_number": "REQ-1"},
    ],
)
def test_create_rejects_invalid_details(staff: TestClient, fields: dict) -> None:
    response = staff.post(URL, json=VALID | fields)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


def test_list_rejects_unknown_status(staff: TestClient) -> None:
    assert staff.get(URL, params={"request_status": "DONE"}).status_code == 422


# --- Behaviour against PostgreSQL ---


def test_create_without_device(
    db_client: TestClient, create: Callable[..., dict], customer_id: str
) -> None:
    created = create(service_category="DTV_INSTALLATION", service_address=" 1 Test Road ")
    assert created["customer_id"] == customer_id
    assert created["device_id"] is None
    assert created["service_address"] == "1 Test Road"
    assert created["created_by_user_id"] == str(USER_ID)
    assert created["request_status"] == "NEW"
    assert created["request_number"].startswith("REQ-")
    assert created["requested_at"]

    url = f"{URL}/{created['request_id']}"
    assert db_client.get(url).json() == created
    assert db_client.get(f"{url}/status").json() == {
        key: created[key] for key in ("request_id", "request_number", "request_status")
    }


def test_device_must_belong_to_the_customer(
    db_client: TestClient, create: Callable[..., dict], customer_id: str
) -> None:
    device_id = new_device(db_client, customer_id)
    assert create(device_id=device_id)["device_id"] == device_id

    other_customer = new_customer(db_client, "0770000002")
    response = db_client.post(
        URL, json=VALID | {"customer_id": other_customer, "device_id": device_id}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "DEVICE_CUSTOMER_MISMATCH"
    assert db_client.get(URL).json()["total"] == 1


def test_unknown_references_return_404(db_client: TestClient, customer_id: str) -> None:
    unknown = str(uuid4())
    body = VALID | {"customer_id": customer_id}
    cases = [
        (db_client.post(URL, json=VALID), "CUSTOMER_NOT_FOUND"),
        (db_client.post(URL, json=body | {"device_id": unknown}), "DEVICE_NOT_FOUND"),
        (db_client.get(f"{URL}/{unknown}"), "SERVICE_REQUEST_NOT_FOUND"),
        (db_client.get(f"{URL}/{unknown}/status"), "SERVICE_REQUEST_NOT_FOUND"),
        (db_client.get(f"{CUSTOMERS}/{unknown}/service-requests"), "CUSTOMER_NOT_FOUND"),
    ]
    for response, code in cases:
        assert (response.status_code, response.json()["code"]) == (404, code)


def test_customer_history_lists_only_their_requests(
    db_client: TestClient, create: Callable[..., dict], customer_id: str
) -> None:
    other_customer = new_customer(db_client, "0770000002")
    created = [create()["request_id"] for _ in range(3)]
    create(customer_id=other_customer)

    def page(number: int) -> dict:
        url = f"{CUSTOMERS}/{customer_id}/service-requests"
        return db_client.get(url, params={"page": number, "page_size": 2}).json()

    assert page(1)["total"] == 3
    assert [item["request_id"] for n in (1, 2) for item in page(n)["items"]] == created[::-1]


def test_list_filters(db_client: TestClient, create: Callable[..., dict], engine: Engine) -> None:
    first, second = create(), create()
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE service_request SET request_status = 'CANCELLED' WHERE request_id = :id"),
            {"id": first["request_id"]},
        )

    def found(**params: str) -> list[str]:
        return [item["request_id"] for item in db_client.get(URL, params=params).json()["items"]]

    assert found() == [second["request_id"], first["request_id"]]
    assert found(request_status="NEW") == [second["request_id"]]
    assert found(request_status="CANCELLED") == [first["request_id"]]
    assert found(request_number=second["request_number"].lower()) == [second["request_id"]]
    assert found(request_number="REQ") == []


def test_concurrent_requests_get_unique_numbers(create: Callable[..., dict]) -> None:
    with ThreadPoolExecutor(max_workers=5) as pool:
        numbers = {request["request_number"] for request in pool.map(lambda _: create(), range(20))}
    assert len(numbers) == 20


@pytest.mark.parametrize("column", ["service_category", "request_channel", "request_status"])
def test_database_rejects_unsupported_values(
    create: Callable[..., dict], engine: Engine, column: str
) -> None:
    create()
    with (
        pytest.raises(IntegrityError, match=f"ck_service_request_{column}"),
        engine.begin() as connection,
    ):
        connection.execute(text(f"UPDATE service_request SET {column} = 'INVALID'"))
