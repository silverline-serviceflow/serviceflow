"""Customer device tests (M4-02). Database tests need PostgreSQL (see README)."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.rbac import StaffRole
from app.utils.serial import normalize_serial
from tests.conftest import new_customer, sign_in

CUSTOMERS = "/api/v1/customers"
URL = "/api/v1/devices"
VALID = {"device_type": "Mobile phone"}

ENDPOINTS = [
    ("POST", f"{CUSTOMERS}/{uuid4()}/devices"),
    ("GET", f"{CUSTOMERS}/{uuid4()}/devices"),
    ("GET", URL),
    ("GET", f"{URL}/{uuid4()}"),
    ("PATCH", f"{URL}/{uuid4()}"),
]


@pytest.fixture()
def customer_id(db_client: TestClient) -> str:
    return new_customer(db_client, "0770000001")


@pytest.fixture()
def create(db_client: TestClient, customer_id: str) -> Callable[..., dict]:
    def _create(owner: str = customer_id, **fields: object) -> dict:
        response = db_client.post(f"{CUSTOMERS}/{owner}/devices", json=VALID | fields)
        assert response.status_code == 201, response.text
        return response.json()

    return _create


# --- Authorization and validation (no database needed) ---


@pytest.mark.parametrize(("method", "url"), ENDPOINTS)
def test_only_authorized_staff_can_access_devices(
    client: TestClient, method: str, url: str
) -> None:
    assert client.request(method, url, json=VALID).status_code == 401
    sign_in(client, StaffRole.TECHNICIAN)
    assert client.request(method, url, json=VALID).status_code == 403


@pytest.mark.parametrize(
    "fields",
    [
        {"device_type": " "},
        {"device_type": "x" * 51},
        {"brand": "x" * 81},
        {"model": "x" * 101},
        {"serial_imei": "x" * 101},
        {"serial_imei": "---"},
        {"notes": "bad\x00note"},
        {"customer_id": str(uuid4())},
    ],
)
def test_create_rejects_invalid_details(staff: TestClient, fields: dict) -> None:
    response = staff.post(f"{CUSTOMERS}/{uuid4()}/devices", json=VALID | fields)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("body", [{}, {"device_type": None}, {"customer_id": str(uuid4())}])
def test_update_rejects_invalid_changes(staff: TestClient, body: dict) -> None:
    assert staff.patch(f"{URL}/{uuid4()}", json=body).status_code == 422


def test_normalize_serial() -> None:
    assert normalize_serial("35-209900-176148 1") == "352099001761481"
    assert normalize_serial(" sn-12 ab ") == "SN-12AB"


# --- Behaviour against PostgreSQL ---


def test_create_and_get(db_client: TestClient, create: Callable[..., dict]) -> None:
    device = create(brand="Test Brand", model=" ", serial_imei="35-209900-176148-1")
    assert device["model"] is None
    assert device["serial_imei"] == "352099001761481"
    assert db_client.get(f"{URL}/{device['device_id']}").json() == device


def test_unknown_customer_and_device_return_404(db_client: TestClient) -> None:
    devices_url = f"{CUSTOMERS}/{uuid4()}/devices"
    for response in (db_client.post(devices_url, json=VALID), db_client.get(devices_url)):
        assert response.status_code == 404
        assert response.json()["code"] == "CUSTOMER_NOT_FOUND"
    device_url = f"{URL}/{uuid4()}"
    for response in (db_client.get(device_url), db_client.patch(device_url, json=VALID)):
        assert response.status_code == 404
        assert response.json()["code"] == "DEVICE_NOT_FOUND"


def test_customer_with_multiple_devices(
    db_client: TestClient, create: Callable[..., dict], customer_id: str
) -> None:
    other_customer = new_customer(db_client, "0770000002")
    without_devices = new_customer(db_client, "0770000003")
    # Several devices without a serial/IMEI are allowed.
    created = [create()["device_id"] for _ in range(3)]
    create(owner=other_customer)

    def page(owner: str, number: int = 1) -> dict:
        params = {"page": number, "page_size": 2}
        return db_client.get(f"{CUSTOMERS}/{owner}/devices", params=params).json()

    listed = [item["device_id"] for n in (1, 2) for item in page(customer_id, n)["items"]]
    assert listed == created[::-1]
    assert page(customer_id)["total"] == 3
    assert page(without_devices) == {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 2,
        "total_pages": 0,
    }


def test_serial_imei_must_be_unique(db_client: TestClient, create: Callable[..., dict]) -> None:
    create(serial_imei="SN 100")
    other = create(serial_imei="SN200")
    other_customer = new_customer(db_client, "0770000002")
    url = f"{URL}/{other['device_id']}"

    duplicate = VALID | {"serial_imei": "sn100"}
    for response in (
        db_client.post(f"{CUSTOMERS}/{other_customer}/devices", json=duplicate),
        db_client.patch(url, json={"serial_imei": "sn100"}),
    ):
        assert response.status_code == 409
        assert response.json()["code"] == "DEVICE_ALREADY_RECORDED"
    assert db_client.get(url).json() == other
    assert db_client.get(URL).json()["total"] == 2


def test_simultaneous_duplicates_store_one_device(db_client: TestClient, customer_id: str) -> None:
    def post(_: int) -> int:
        body = VALID | {"serial_imei": "SN300"}
        return db_client.post(f"{CUSTOMERS}/{customer_id}/devices", json=body).status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        assert sorted(pool.map(post, range(5))) == [201, 409, 409, 409, 409]


def test_search(db_client: TestClient, create: Callable[..., dict]) -> None:
    phone = create(brand="Alpha", model="A_1", serial_imei="352099001761481")["device_id"]
    router = create(device_type="Router", brand="Beta", serial_imei="RT-500")["device_id"]

    def found(**params: str) -> list[str]:
        response = db_client.get(URL, params=params)
        assert response.status_code == 200, response.text
        assert response.json()["total"] == len(response.json()["items"])
        return [item["device_id"] for item in response.json()["items"]]

    assert found() == [router, phone]
    assert found(search="alpha") == [phone]
    assert found(search="router") == [router]
    assert found(search="a_1") == [phone]
    assert found(search="%") == []
    assert found(search="35-2099") == [phone]
    assert found(search="rt-5") == [router]
    assert found(serial_imei="35-209900-176148-1") == [phone]
    assert found(serial_imei="3520") == []


def test_update_changes_only_supplied_fields(
    db_client: TestClient, create: Callable[..., dict]
) -> None:
    device = create(brand="Old", serial_imei="SN400", notes="Scratched")
    url = f"{URL}/{device['device_id']}"
    response = db_client.patch(url, json={"brand": "New", "notes": None})
    assert response.status_code == 200
    assert response.json() == device | {"brand": "New", "notes": None}
    assert db_client.get(url).json() == response.json()
