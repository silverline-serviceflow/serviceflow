"""Customer record tests (M4-01). Database tests need PostgreSQL (see README)."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.rbac import StaffRole
from app.utils.phone import equivalent_phones
from tests.conftest import sign_in

URL = "/api/v1/customers"
VALID = {"full_name": "Test Customer", "phone_primary": "0770000001"}


@pytest.fixture()
def create(db_client: TestClient) -> Callable[..., dict]:
    def _create(**fields: object) -> dict:
        response = db_client.post(URL, json=VALID | fields)
        assert response.status_code == 201, response.text
        return response.json()

    return _create


# --- Authorization and validation (no database needed) ---

ENDPOINTS = [
    ("POST", URL),
    ("GET", URL),
    ("GET", f"{URL}/{uuid4()}"),
    ("PATCH", f"{URL}/{uuid4()}"),
]


@pytest.mark.parametrize(("method", "url"), ENDPOINTS)
def test_requires_authentication(client: TestClient, method: str, url: str) -> None:
    response = client.request(method, url, json=VALID)
    assert response.status_code == 401
    assert response.json()["code"] == "AUTHENTICATION_REQUIRED"


@pytest.mark.parametrize(("method", "url"), ENDPOINTS)
def test_technician_is_forbidden(client: TestClient, method: str, url: str) -> None:
    sign_in(client, StaffRole.TECHNICIAN)
    response = client.request(method, url, json=VALID)
    assert response.status_code == 403
    assert response.json()["code"] == "INSUFFICIENT_PERMISSIONS"


@pytest.mark.parametrize(
    "fields",
    [
        {"full_name": "   "},
        {"full_name": "x" * 151},
        {"full_name": "bad\x00name"},
        {"phone_primary": "12345"},
        {"phone_primary": "077-CALL-ME"},
        {"phone_primary": "1234567890123456"},
        {"phone_secondary": "abc"},
        {"email": "not-an-email"},
        {"city": "x" * 101},
        {"password": "customers-have-no-login"},
    ],
)
def test_create_rejects_invalid_details(staff: TestClient, fields: dict) -> None:
    response = staff.post(URL, json=VALID | fields)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    "body", [{}, {"allow_duplicate_phone": True}, {"full_name": None}, {"phone_primary": None}]
)
def test_update_rejects_empty_or_null_required_fields(staff: TestClient, body: dict) -> None:
    assert staff.patch(f"{URL}/{uuid4()}", json=body).status_code == 422


@pytest.mark.parametrize("query", ["page=0", "page_size=101", "phone=12"])
def test_search_rejects_invalid_parameters(staff: TestClient, query: str) -> None:
    assert staff.get(f"{URL}?{query}").status_code == 422


def test_search_rejects_control_characters(staff: TestClient) -> None:
    assert staff.get(f"{URL}?search=%00").status_code == 400


def test_equivalent_phones() -> None:
    same_line = {"0771234567", "+94771234567", "94771234567"}
    for phone in ("077 123 4567", "+94 (77) 123-4567", "94771234567"):
        assert equivalent_phones(phone) == same_line
    assert equivalent_phones("+14155550100") == {"+14155550100"}


# --- Behaviour against PostgreSQL ---


def test_create_and_get(db_client: TestClient, create: Callable[..., dict]) -> None:
    customer = create(full_name="  Test Customer ", phone_primary="077 000-0001", email=" ")
    assert customer["full_name"] == "Test Customer"
    assert customer["phone_primary"] == "0770000001"
    assert customer["email"] is None
    assert customer["customer_code"].startswith("CUS-")
    assert db_client.get(f"{URL}/{customer['customer_id']}").json() == customer


def test_manager_can_create(db_client: TestClient) -> None:
    sign_in(db_client, StaffRole.MANAGER)
    assert db_client.post(URL, json=VALID).status_code == 201


def test_unknown_customer_returns_404(db_client: TestClient) -> None:
    for response in (
        db_client.get(f"{URL}/{uuid4()}"),
        db_client.patch(f"{URL}/{uuid4()}", json={"city": "Test City"}),
    ):
        assert response.status_code == 404
        assert response.json()["code"] == "CUSTOMER_NOT_FOUND"


@pytest.mark.parametrize(
    "fields",
    [
        {"phone_primary": "+94 77 000 0001"},
        {"phone_primary": "0770000009", "phone_secondary": "0770000001"},
        {"phone_primary": "0770000002"},
    ],
)
def test_duplicate_phone_needs_confirmation(
    db_client: TestClient, create: Callable[..., dict], fields: dict
) -> None:
    create(phone_secondary="0770000002")
    response = db_client.post(URL, json=VALID | fields)
    assert response.status_code == 409
    assert response.json()["code"] == "POSSIBLE_DUPLICATE_CUSTOMER"
    assert db_client.get(URL).json()["total"] == 1

    create(**fields, allow_duplicate_phone=True)
    assert db_client.get(URL).json()["total"] == 2


def test_search(db_client: TestClient, create: Callable[..., dict]) -> None:
    first = create(full_name="Alpha Tester", phone_primary="0770000001")
    second = create(
        full_name="Beta_100% Tester", phone_primary="+94770000002", phone_secondary="0110000003"
    )

    def found(**params: str) -> list[str]:
        response = db_client.get(URL, params=params)
        assert response.status_code == 200, response.text
        assert response.json()["total"] == len(response.json()["items"])
        return [item["customer_id"] for item in response.json()["items"]]

    assert found() == [first["customer_id"], second["customer_id"]]
    assert found(search="alpha") == [first["customer_id"]]
    assert found(search=second["customer_code"].lower()) == [second["customer_id"]]
    assert found(search="077 0000") == [first["customer_id"], second["customer_id"]]
    assert found(search="0%") == [second["customer_id"]]
    assert found(search="a_1") == [second["customer_id"]]
    assert found(phone="0770000002") == [second["customer_id"]]
    assert found(phone="+94110000003") == [second["customer_id"]]
    assert found(search="alpha", phone="0770000002") == []


def test_search_pagination(db_client: TestClient, create: Callable[..., dict]) -> None:
    for number in range(3):
        create(full_name=f"Customer {number}", phone_primary=f"077000000{number}")
    body = db_client.get(URL, params={"page": 2, "page_size": 2}).json()
    assert (body["total"], body["page"], body["page_size"]) == (3, 2, 2)
    assert [item["full_name"] for item in body["items"]] == ["Customer 2"]


def test_update_changes_only_supplied_fields(
    db_client: TestClient, create: Callable[..., dict]
) -> None:
    customer = create(email="test@example.com", city="Old City")
    response = db_client.patch(
        f"{URL}/{customer['customer_id']}", json={"city": "New City", "email": None}
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["updated_at"] > customer["updated_at"]
    assert updated == customer | {
        "city": "New City",
        "email": None,
        "updated_at": updated["updated_at"],
    }
    assert db_client.get(f"{URL}/{customer['customer_id']}").json() == updated


def test_update_checks_new_phone_numbers(
    db_client: TestClient, create: Callable[..., dict]
) -> None:
    create()
    other = create(phone_primary="0770000002")
    url = f"{URL}/{other['customer_id']}"

    assert db_client.patch(url, json={"phone_primary": "0770000001"}).status_code == 409
    assert db_client.get(url).json() == other
    # Rewriting the customer's own number is not a duplicate.
    assert db_client.patch(url, json={"phone_primary": "+94770000002"}).status_code == 200
    confirmed = {"phone_primary": "0770000001", "allow_duplicate_phone": True}
    assert db_client.patch(url, json=confirmed).status_code == 200


def test_concurrent_creates_get_unique_codes(create: Callable[..., dict]) -> None:
    with ThreadPoolExecutor(max_workers=5) as pool:
        customers = list(pool.map(lambda n: create(phone_primary=f"07700001{n:02d}"), range(20)))
    assert len({customer["customer_code"] for customer in customers}) == 20
