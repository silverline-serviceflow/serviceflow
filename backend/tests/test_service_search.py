"""Request/job search and service history tests (M4-08). Database tests need PostgreSQL."""

from collections.abc import Callable
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, text
from sqlalchemy.engine import Engine

from app.core.rbac import StaffRole
from app.models.domain import technician, technician_assignment
from tests.conftest import USER_ID, sign_in

CUSTOMERS = "/api/v1/customers"
REQUESTS = "/api/v1/service-requests"
JOBS = "/api/v1/service-jobs"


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


def new_job(client: TestClient, request_id: str, job_type: str = "MOBILE_REPAIR") -> dict:
    body = {"job_type": job_type, "service_mode": "IN_STORE"}
    return post(client, f"{REQUESTS}/{request_id}/jobs", body)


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


# --- Service jobs ---


def test_only_authorized_staff_can_list_jobs(client: TestClient) -> None:
    assert client.get(JOBS).status_code == 401
    sign_in(client, StaffRole.TECHNICIAN)
    assert client.get(JOBS).status_code == 403


@pytest.mark.parametrize("query", ["current_status=DONE", "job_type=TV", "technician_id=1"])
def test_job_filters_are_validated(staff: TestClient, query: str) -> None:
    assert staff.get(f"{JOBS}?{query}").status_code == 422


def test_job_search_and_filters(
    manager: TestClient, intake: Callable[..., dict], engine: Engine
) -> None:
    first = intake("Alpha One", "0770000001", "SN-100")
    second = intake("Beta Two", "0770000002", "SN-200")
    job_a = new_job(manager, first["request_id"])
    job_b = new_job(manager, second["request_id"], "OTHER")
    a, b = job_a["job_id"], job_b["job_id"]
    assert manager.patch(f"{JOBS}/{b}/status", json={"new_status": "APPROVED"}).status_code == 200
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE service_job SET received_at = '2026-01-15T12:00:00Z' WHERE job_id = :id"),
            {"id": a},
        )
    sign_in(manager, StaffRole.FRONT_DESK)

    def found(**params: object) -> list[str]:
        return ids(manager, JOBS, "job_id", **params)

    assert found() == [b, a]
    assert found(search=job_a["job_number"].lower()) == [a]
    assert found(search=second["request_number"]) == [b]
    assert found(search="alpha") == [a]
    assert found(search="0770000002") == [b]
    assert found(search="sn-2") == [b]
    assert found(search="nobody") == []
    assert found(current_status="APPROVED") == [b]
    assert found(job_type="OTHER") == [b]
    assert found(date_from="2026-01-15", date_to="2026-01-15") == [a]
    assert found(search="alpha", current_status="APPROVED") == []


def test_job_list_filters_by_technician(
    manager: TestClient, intake: Callable[..., dict], engine: Engine
) -> None:
    request_id = intake("Alpha One", "0770000001", "SN-100")["request_id"]
    jobs = {status: new_job(manager, request_id)["job_id"] for status in ("ACTIVE", "COMPLETED")}
    jobs["CANCELLED"] = new_job(manager, request_id)["job_id"]
    new_job(manager, request_id)
    try:
        with engine.begin() as connection:
            technician_id = connection.scalar(
                insert(technician)
                .values(user_id=USER_ID, employee_code="T-1", employment_status="ACTIVE")
                .returning(technician.c.technician_id)
            )
            for status, job_id in jobs.items():
                connection.execute(
                    insert(technician_assignment).values(
                        job_id=job_id,
                        technician_id=technician_id,
                        assigned_by_user_id=USER_ID,
                        assignment_role="PRIMARY",
                        assignment_status=status,
                    )
                )
        found = ids(manager, JOBS, "job_id", technician_id=technician_id)
        assert found == [jobs["COMPLETED"], jobs["ACTIVE"]]
        assert ids(manager, JOBS, "job_id", technician_id=uuid4()) == []
    finally:
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE technician CASCADE"))


def test_job_list_pagination(manager: TestClient, intake: Callable[..., dict]) -> None:
    request_id = intake("Alpha One", "0770000001", "SN-100")["request_id"]
    created = [new_job(manager, request_id)["job_id"] for _ in range(3)]
    pages = [manager.get(JOBS, params={"page": n, "page_size": 2}).json() for n in (1, 2)]
    assert (pages[0]["total"], pages[0]["total_pages"]) == (3, 2)
    assert [item["job_id"] for page in pages for item in page["items"]] == created[::-1]


# --- Service history ---


@pytest.mark.parametrize("resource", ["customers", "devices"])
def test_only_authorized_staff_can_read_history(client: TestClient, resource: str) -> None:
    url = f"/api/v1/{resource}/{uuid4()}/service-history"
    assert client.get(url).status_code == 401
    sign_in(client, StaffRole.TECHNICIAN)
    assert client.get(url).status_code == 403


@pytest.mark.parametrize(
    ("resource", "code"), [("customers", "CUSTOMER_NOT_FOUND"), ("devices", "DEVICE_NOT_FOUND")]
)
def test_unknown_history_owner_returns_404(manager: TestClient, resource: str, code: str) -> None:
    response = manager.get(f"/api/v1/{resource}/{uuid4()}/service-history")
    assert (response.status_code, response.json()["code"]) == (404, code)


def test_customer_and_device_history(manager: TestClient, intake: Callable[..., dict]) -> None:
    first = intake("Alpha One", "0770000001", "SN-100")
    other = intake("Beta Two", "0770000002", "SN-200")
    new_job(manager, other["request_id"])
    without_device = new_request(manager, first["customer_id"], None)
    jobs = [new_job(manager, first["request_id"]) for _ in range(2)]
    sign_in(manager, StaffRole.FRONT_DESK)

    customer = manager.get(f"{CUSTOMERS}/{first['customer_id']}/service-history").json()
    assert customer["total"] == 2
    assert customer["items"][0] == {"request": without_device, "jobs": []}
    assert customer["items"][1]["request"] == first | {"request_status": "CONVERTED"}
    assert customer["items"][1]["jobs"] == jobs[::-1]

    device = manager.get(f"/api/v1/devices/{first['device_id']}/service-history").json()
    assert device["total"] == 1
    assert device["items"] == [customer["items"][1]]


def test_history_pagination(manager: TestClient, intake: Callable[..., dict]) -> None:
    first = intake("Alpha One", "0770000001", "SN-100")
    url = f"{CUSTOMERS}/{first['customer_id']}/service-history"
    latest = new_request(manager, first["customer_id"], first["device_id"])
    pages = [manager.get(url, params={"page": n, "page_size": 1}).json() for n in (1, 2, 3)]
    found = [entry["request"]["request_id"] for page in pages for entry in page["items"]]
    assert found == [latest["request_id"], first["request_id"]]
