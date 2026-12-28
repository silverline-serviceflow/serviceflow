"""Request review and job card tests (M4-04). Database tests need PostgreSQL."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.core.rbac import StaffRole
from tests.conftest import USER_ID, new_customer, sign_in

REQUESTS = "/api/v1/service-requests"
JOBS = "/api/v1/service-jobs"
VALID = {"job_type": "MOBILE_REPAIR", "service_mode": "IN_STORE"}


@pytest.fixture()
def manager(db_client: TestClient) -> TestClient:
    sign_in(db_client, StaffRole.MANAGER)
    return db_client


@pytest.fixture()
def new_request(manager: TestClient) -> Callable[[], str]:
    customer_id = new_customer(manager, "0770000001")

    def _create() -> str:
        body = {
            "customer_id": customer_id,
            "service_category": "MOBILE_REPAIR",
            "request_channel": "WALK_IN",
            "reported_issue": "Cracked screen",
        }
        response = manager.post(REQUESTS, json=body)
        assert response.status_code == 201, response.text
        return response.json()["request_id"]

    return _create


def review(client: TestClient, request_id: str, status: str) -> int:
    url = f"{REQUESTS}/{request_id}/status"
    return client.patch(url, json={"request_status": status}).status_code


def status_of(client: TestClient, request_id: str) -> str:
    return client.get(f"{REQUESTS}/{request_id}/status").json()["request_status"]


# --- Authorization and validation (no database needed) ---

MANAGER_ONLY = [
    ("PATCH", f"{REQUESTS}/{uuid4()}/status", {"request_status": "UNDER_REVIEW"}),
    ("POST", f"{REQUESTS}/{uuid4()}/jobs", VALID),
]
READ = [("GET", f"{REQUESTS}/{uuid4()}/jobs", None), ("GET", f"{JOBS}/{uuid4()}", None)]


@pytest.mark.parametrize(("method", "url", "body"), MANAGER_ONLY + READ)
def test_only_authorized_staff_have_access(
    client: TestClient, method: str, url: str, body: dict | None
) -> None:
    assert client.request(method, url, json=body).status_code == 401
    sign_in(client, StaffRole.TECHNICIAN)
    assert client.request(method, url, json=body).status_code == 403


@pytest.mark.parametrize(("method", "url", "body"), MANAGER_ONLY)
def test_front_desk_cannot_review_or_create_jobs(
    staff: TestClient, method: str, url: str, body: dict
) -> None:
    assert staff.request(method, url, json=body).status_code == 403


@pytest.mark.parametrize("status", ["NEW", "CONVERTED", "DONE", None])
def test_review_rejects_other_statuses(client: TestClient, status: str | None) -> None:
    sign_in(client, StaffRole.MANAGER)
    assert review(client, str(uuid4()), status) == 422


@pytest.mark.parametrize(
    "fields",
    [
        {"job_type": None},
        {"job_type": "TV"},
        {"service_mode": "REMOTE"},
        {"priority": "ASAP"},
        {"estimated_cost": -1},
        {"estimated_cost": "10.555"},
        {"estimated_cost": "10000000000.00"},
        {"target_completion_at": "2020-01-01T00:00:00Z"},
        {"target_completion_at": "9999-12-31T23:59:59-10:00"},
        {"target_completion_at": "2090-01-01T00:00:00"},
        {"notes": "x" * 2001},
        # Set by the server or by later workflow steps.
        {"current_status": "COMPLETED"},
        {"final_cost": 10},
    ],
)
def test_create_rejects_invalid_details(client: TestClient, fields: dict) -> None:
    sign_in(client, StaffRole.MANAGER)
    response = client.post(f"{REQUESTS}/{uuid4()}/jobs", json=VALID | fields)
    assert response.status_code == 422, response.text
    assert response.json()["code"] == "VALIDATION_ERROR"


# --- Behaviour against PostgreSQL ---


def test_create_job_converts_request(manager: TestClient, new_request: Callable[[], str]) -> None:
    request_id = new_request()
    target = datetime.now(UTC) + timedelta(days=2)
    response = manager.post(
        f"{REQUESTS}/{request_id}/jobs",
        json=VALID
        | {
            "priority": "HIGH",
            "estimated_cost": "1500.50",
            "target_completion_at": target.isoformat(),
            "notes": " Fragile ",
        },
    )
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["job_number"].startswith("JOB-")
    assert job["request_id"] == request_id
    assert job["created_by_user_id"] == str(USER_ID)
    assert job["current_status"] == "CREATED"
    assert (job["priority"], job["estimated_cost"], job["notes"]) == ("HIGH", "1500.50", "Fragile")
    assert datetime.fromisoformat(job["target_completion_at"]) == target
    assert job["final_cost"] is None
    assert job["completed_at"] is None
    assert status_of(manager, request_id) == "CONVERTED"

    # Front desk staff can look up the job but not create one.
    sign_in(manager, StaffRole.FRONT_DESK)
    assert manager.get(f"{JOBS}/{job['job_id']}").json() == job


def test_request_can_have_several_jobs(manager: TestClient, new_request: Callable[[], str]) -> None:
    request_id, other = new_request(), new_request()
    url = f"{REQUESTS}/{request_id}/jobs"
    created = [manager.post(url, json=VALID).json() for _ in range(2)]
    manager.post(f"{REQUESTS}/{other}/jobs", json=VALID)

    assert created[0]["priority"] == "NORMAL"
    listed = manager.get(url).json()
    assert listed["total"] == 2
    assert listed["items"] == created[::-1]


def test_unknown_request_and_job_return_404(manager: TestClient) -> None:
    unknown = f"{REQUESTS}/{uuid4()}"
    assert manager.post(f"{unknown}/jobs", json=VALID).status_code == 404
    assert manager.get(f"{unknown}/jobs").status_code == 404
    assert review(manager, str(uuid4()), "REJECTED") == 404
    response = manager.get(f"{JOBS}/{uuid4()}")
    assert (response.status_code, response.json()["code"]) == (404, "SERVICE_JOB_NOT_FOUND")


@pytest.mark.parametrize("final", ["REJECTED", "CANCELLED"])
def test_review_flow(manager: TestClient, new_request: Callable[[], str], final: str) -> None:
    request_id = new_request()
    assert review(manager, request_id, "UNDER_REVIEW") == 200
    assert review(manager, request_id, "UNDER_REVIEW") == 422
    assert review(manager, request_id, final) == 200

    # A closed request cannot be reopened or turned into a job.
    assert review(manager, request_id, "UNDER_REVIEW") == 422
    response = manager.post(f"{REQUESTS}/{request_id}/jobs", json=VALID)
    assert (response.status_code, response.json()["code"]) == (422, "INVALID_REQUEST_STATUS")
    assert status_of(manager, request_id) == final
    assert manager.get(f"{REQUESTS}/{request_id}/jobs").json()["total"] == 0


def test_converted_request_cannot_be_cancelled(
    manager: TestClient, new_request: Callable[[], str]
) -> None:
    request_id = new_request()
    assert manager.post(f"{REQUESTS}/{request_id}/jobs", json=VALID).status_code == 201
    assert review(manager, request_id, "CANCELLED") == 422
    assert status_of(manager, request_id) == "CONVERTED"


def test_simultaneous_cancel_and_convert_stay_consistent(
    manager: TestClient, new_request: Callable[[], str]
) -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(10):
            request_id = new_request()
            url = f"{REQUESTS}/{request_id}/jobs"
            cancel = pool.submit(review, manager, request_id, "CANCELLED")
            convert = pool.submit(manager.post, url, json=VALID)
            outcome = (cancel.result(), convert.result().status_code)
            assert outcome in {(200, 422), (422, 201)}
            jobs = manager.get(url).json()["total"]
            assert (status_of(manager, request_id), jobs) in {("CANCELLED", 0), ("CONVERTED", 1)}


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("estimated_cost = -1", "ck_service_job_estimated_cost"),
        ("final_cost = -1", "ck_service_job_final_cost"),
        (
            "target_completion_at = received_at - interval '1 second'",
            "ck_service_job_target_completion_at",
        ),
        ("current_status = 'INVALID'", "ck_service_job_current_status"),
        ("job_type = 'INVALID'", "ck_service_job_job_type"),
        ("service_mode = 'INVALID'", "ck_service_job_service_mode"),
        ("priority = 'INVALID'", "ck_service_job_priority"),
    ],
)
def test_database_rejects_invalid_jobs(
    manager: TestClient,
    new_request: Callable[[], str],
    engine: Engine,
    change: str,
    constraint: str,
) -> None:
    assert manager.post(f"{REQUESTS}/{new_request()}/jobs", json=VALID).status_code == 201
    with pytest.raises(IntegrityError, match=constraint), engine.begin() as connection:
        connection.execute(text(f"UPDATE service_job SET {change}"))
