"""Job status and history tests (M4-06). Database tests need PostgreSQL (see README)."""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.core.rbac import StaffRole
from app.models.service_job import JobStatus
from tests.conftest import JOBS, USER_ID, change_status, prepare_to_close, sign_in

ALLOWED = {
    "CREATED": {"AWAITING_CUSTOMER_APPROVAL", "APPROVED", "CANCELLED"},
    "AWAITING_CUSTOMER_APPROVAL": {"APPROVED", "CANCELLED"},
    "APPROVED": {"ASSIGNED", "CANCELLED"},
    "ASSIGNED": {"IN_PROGRESS", "CANCELLED"},
    "IN_PROGRESS": {"ON_HOLD", "COMPLETED"},
    "ON_HOLD": {"IN_PROGRESS", "CANCELLED"},
    "COMPLETED": {"CLOSED"},
    "CANCELLED": set(),
    "CLOSED": set(),
}


def history(client: TestClient, job_id: str) -> list[dict]:
    response = client.get(f"{JOBS}/{job_id}/status-history")
    assert response.status_code == 200, response.text
    return response.json()["items"]


# --- Authorization and validation (no database needed) ---


def test_only_authorized_staff_have_access(client: TestClient) -> None:
    job_id = str(uuid4())
    history_url = f"{JOBS}/{job_id}/status-history"
    assert change_status(client, job_id, "APPROVED").status_code == 401
    assert client.get(history_url).status_code == 401
    sign_in(client, StaffRole.FRONT_DESK)
    assert change_status(client, job_id, "APPROVED").status_code == 403
    sign_in(client, StaffRole.TECHNICIAN)
    assert client.get(history_url).status_code == 403


@pytest.mark.parametrize(
    "fields",
    [
        {"new_status": "DONE"},
        {"new_status": None},
        {"change_note": "x" * 1001},
        {"change_note": "bad\x00note"},
        # Set by the server, never by the caller.
        {"previous_status": "CREATED"},
        {"changed_by_user_id": str(uuid4())},
        {"completed_at": "2026-01-01T00:00:00Z"},
    ],
)
def test_change_rejects_invalid_details(client: TestClient, fields: dict) -> None:
    sign_in(client, StaffRole.MANAGER)
    response = client.patch(f"{JOBS}/{uuid4()}/status", json={"new_status": "APPROVED"} | fields)
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"


# --- Behaviour against PostgreSQL ---


def test_new_job_has_one_history_entry(manager: TestClient, new_job: Callable[..., str]) -> None:
    job_id = new_job()
    (entry,) = history(manager, job_id)
    assert (entry["previous_status"], entry["new_status"]) == (None, "CREATED")
    assert (entry["job_id"], entry["changed_by_user_id"]) == (job_id, str(USER_ID))
    assert entry["changed_at"] == manager.get(f"{JOBS}/{job_id}").json()["received_at"]


@pytest.mark.parametrize("current", list(JobStatus))
def test_only_allowed_transitions_succeed(
    manager: TestClient, new_job: Callable[..., str], current: str
) -> None:
    for new in JobStatus:
        job_id = new_job(current)
        before = (manager.get(f"{JOBS}/{job_id}").json(), history(manager, job_id))
        response = change_status(manager, job_id, new)
        if new in ALLOWED[current]:
            assert response.status_code == 200, (current, new)
            assert response.json()["current_status"] == new
            latest, *earlier = history(manager, job_id)
            assert (latest["previous_status"], latest["new_status"]) == (current, new)
            assert earlier == before[1]
        else:
            assert response.status_code == 422, (current, new)
            assert response.json()["code"] == "INVALID_JOB_STATUS"
            assert (manager.get(f"{JOBS}/{job_id}").json(), history(manager, job_id)) == before


def test_completing_records_time_and_note(manager: TestClient, new_job: Callable[..., str]) -> None:
    job_id = new_job("IN_PROGRESS")
    assert manager.get(f"{JOBS}/{job_id}").json()["completed_at"] is None
    job = change_status(manager, job_id, "COMPLETED", change_note=" Screen replaced ").json()
    latest = history(manager, job_id)[0]
    assert latest["change_note"] == "Screen replaced"
    assert latest["changed_by_user_id"] == str(USER_ID)
    assert datetime.fromisoformat(job["completed_at"]) == datetime.fromisoformat(
        latest["changed_at"]
    )
    # Closing keeps the original completion time.
    prepare_to_close(manager, job_id)
    assert change_status(manager, job_id, "CLOSED").json()["completed_at"] == job["completed_at"]


def test_history_is_paginated_newest_first(
    manager: TestClient, new_job: Callable[..., str]
) -> None:
    job_id = new_job("IN_PROGRESS")
    url = f"{JOBS}/{job_id}/status-history"
    pages = [manager.get(url, params={"page": n, "page_size": 3}).json() for n in (1, 2)]
    assert pages[0]["total"] == 4
    assert [entry["new_status"] for page in pages for entry in page["items"]] == [
        "IN_PROGRESS",
        "ASSIGNED",
        "APPROVED",
        "CREATED",
    ]
    sign_in(manager, StaffRole.FRONT_DESK)
    assert manager.get(url).status_code == 200


def test_unknown_job_returns_404(manager: TestClient) -> None:
    job_id = str(uuid4())
    for response in (
        change_status(manager, job_id, "APPROVED"),
        manager.get(f"{JOBS}/{job_id}/status-history"),
    ):
        assert (response.status_code, response.json()["code"]) == (404, "SERVICE_JOB_NOT_FOUND")


def test_assigned_technician_reports_progress(
    manager: TestClient,
    new_job: Callable[..., str],
    assign: Callable[..., None],
    record_work: Callable[[str], None],
) -> None:
    job_id = new_job("ASSIGNED")
    assign(job_id)
    record_work(job_id)
    sign_in(manager, StaffRole.TECHNICIAN)
    for status in ("IN_PROGRESS", "ON_HOLD", "IN_PROGRESS", "COMPLETED"):
        assert change_status(manager, job_id, status).status_code == 200


@pytest.mark.parametrize(
    ("current", "new"),
    [
        ("CREATED", "APPROVED"),
        ("APPROVED", "ASSIGNED"),
        ("ON_HOLD", "CANCELLED"),
        ("COMPLETED", "CLOSED"),
    ],
)
def test_technician_cannot_make_manager_decisions(
    manager: TestClient,
    new_job: Callable[..., str],
    assign: Callable[..., None],
    current: str,
    new: str,
) -> None:
    job_id = new_job(current)
    assign(job_id)
    sign_in(manager, StaffRole.TECHNICIAN)
    response = change_status(manager, job_id, new)
    assert (response.status_code, response.json()["code"]) == (403, "JOB_STATUS_NOT_PERMITTED")


@pytest.mark.parametrize("assignment", [None, "OTHER_JOB", "COMPLETED", "CANCELLED"])
def test_technician_cannot_change_unassigned_jobs(
    manager: TestClient,
    new_job: Callable[..., str],
    assign: Callable[..., None],
    assignment: str | None,
) -> None:
    job_id = new_job("ASSIGNED")
    if assignment == "OTHER_JOB":
        assign(new_job("ASSIGNED"))
    elif assignment:
        assign(job_id, assignment)
    sign_in(manager, StaffRole.TECHNICIAN)
    response = change_status(manager, job_id, "IN_PROGRESS")
    assert (response.status_code, response.json()["code"]) == (403, "JOB_NOT_ASSIGNED")
    sign_in(manager, StaffRole.MANAGER)
    assert len(history(manager, job_id)) == 3


def test_simultaneous_changes_apply_once(manager: TestClient, new_job: Callable[..., str]) -> None:
    job_id = new_job("IN_PROGRESS")
    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(
            pool.map(lambda _: change_status(manager, job_id, "COMPLETED").status_code, range(5))
        )
    assert sorted(codes) == [200, 422, 422, 422, 422]
    assert len(history(manager, job_id)) == 5


def test_job_is_unchanged_when_history_cannot_be_saved(
    manager: TestClient, new_job: Callable[..., str], engine: Engine
) -> None:
    job_id = new_job()
    with engine.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE job_status_history ADD CONSTRAINT block_approved "
                "CHECK (new_status <> 'APPROVED') NOT VALID"
            )
        )
    try:
        with pytest.raises(IntegrityError):
            change_status(manager, job_id, "APPROVED")
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE job_status_history DROP CONSTRAINT block_approved")
            )
    assert manager.get(f"{JOBS}/{job_id}").json()["current_status"] == "CREATED"
    assert len(history(manager, job_id)) == 1
