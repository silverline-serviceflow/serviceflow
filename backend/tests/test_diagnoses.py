"""Diagnosis tests (M4-05). Database tests need PostgreSQL (see README)."""

from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.rbac import StaffRole
from tests.conftest import JOBS, change_status, sign_in

VALID = {"findings": "Cracked display"}
OTHER_USER = UUID(int=2)


def url(job_id: object) -> str:
    return f"{JOBS}/{job_id}/diagnosis"


def outcome(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


# --- Authorization and validation (no database needed) ---


def test_authentication_is_required(client: TestClient) -> None:
    assert client.post(url(uuid4()), json=VALID).status_code == 401
    assert client.get(url(uuid4())).status_code == 401


def test_only_technicians_record_and_front_desk_cannot_view(client: TestClient) -> None:
    for role in (StaffRole.MANAGER, StaffRole.FRONT_DESK):
        sign_in(client, role)
        assert client.post(url(uuid4()), json=VALID).status_code == 403
    assert client.get(url(uuid4())).status_code == 403


@pytest.mark.parametrize(
    "fields",
    [
        {"findings": None},
        {"findings": "  "},
        {"findings": "x" * 4001},
        {"work_performed": "x" * 4001},
        {"notes": "bad\x00note"},
        # Set by the server, never by the caller.
        {"technician_id": str(uuid4())},
        {"job_id": str(uuid4())},
        {"diagnosed_at": "2026-01-01T00:00:00Z"},
    ],
)
def test_create_rejects_invalid_details(client: TestClient, fields: dict) -> None:
    sign_in(client, StaffRole.TECHNICIAN)
    assert outcome(client.post(url(uuid4()), json=VALID | fields)) == (422, "VALIDATION_ERROR")


# --- Behaviour against PostgreSQL ---


def test_assigned_technician_records_findings(
    manager: TestClient, new_job: Callable[..., str], assign: Callable[..., str]
) -> None:
    job_id = new_job("IN_PROGRESS", ready=False)
    technician_id = assign(job_id)
    sign_in(manager, StaffRole.TECHNICIAN)
    body = {
        "findings": " Cracked display ",
        "recommended_action": "Replace display",
        "work_performed": "Fitted new display",
        "notes": " ",
    }
    response = manager.post(url(job_id), json=body)
    assert response.status_code == 201, response.text
    created = response.json()
    assert (created["job_id"], created["technician_id"]) == (job_id, technician_id)
    assert (created["findings"], created["notes"]) == ("Cracked display", None)
    assert created["work_performed"] == "Fitted new display"
    assert created["diagnosed_at"]

    assert manager.get(url(job_id)).json()["items"] == [created]
    sign_in(manager, StaffRole.MANAGER)
    assert manager.get(url(job_id)).json()["items"] == [created]


def test_job_can_have_several_diagnoses(
    manager: TestClient, new_job: Callable[..., str], assign: Callable[..., str]
) -> None:
    job_id = new_job("ASSIGNED")
    assign(job_id)
    without_diagnosis = new_job()
    sign_in(manager, StaffRole.TECHNICIAN)
    for number in range(3):
        body = {"findings": f"Finding {number}"}
        assert manager.post(url(job_id), json=body).status_code == 201

    sign_in(manager, StaffRole.MANAGER)
    pages = [manager.get(url(job_id), params={"page": n, "page_size": 2}).json() for n in (1, 2)]
    assert pages[0]["total"] == 3
    assert [item["findings"] for page in pages for item in page["items"]] == [
        "Finding 2",
        "Finding 1",
        "Finding 0",
    ]
    assert manager.get(url(without_diagnosis)).json()["total"] == 0


@pytest.mark.parametrize("assignment", [None, "COMPLETED", "CANCELLED", "OTHER_TECHNICIAN"])
def test_unassigned_technician_has_no_access(
    manager: TestClient,
    new_job: Callable[..., str],
    assign: Callable[..., str],
    assignment: str | None,
) -> None:
    job_id = new_job("ASSIGNED")
    if assignment == "OTHER_TECHNICIAN":
        assign(job_id, user_id=OTHER_USER)
    elif assignment:
        assign(job_id, assignment)
    sign_in(manager, StaffRole.TECHNICIAN)
    assert outcome(manager.post(url(job_id), json=VALID)) == (403, "JOB_NOT_ASSIGNED")
    assert outcome(manager.get(url(job_id))) == (403, "JOB_NOT_ASSIGNED")
    sign_in(manager, StaffRole.MANAGER)
    assert manager.get(url(job_id)).json()["total"] == 0


@pytest.mark.parametrize("status", ["CANCELLED", "CLOSED"])
def test_finished_job_is_read_only(
    manager: TestClient, new_job: Callable[..., str], assign: Callable[..., str], status: str
) -> None:
    job_id = new_job("ASSIGNED" if status == "CANCELLED" else "COMPLETED")
    assign(job_id)
    sign_in(manager, StaffRole.TECHNICIAN)
    assert manager.post(url(job_id), json=VALID).status_code == 201
    total = manager.get(url(job_id)).json()["total"]
    sign_in(manager, StaffRole.MANAGER)
    assert change_status(manager, job_id, status).status_code == 200
    sign_in(manager, StaffRole.TECHNICIAN)
    assert outcome(manager.post(url(job_id), json=VALID)) == (422, "JOB_FINISHED")
    assert manager.get(url(job_id)).json()["total"] == total


def test_unknown_job_returns_404(manager: TestClient) -> None:
    assert outcome(manager.get(url(uuid4()))) == (404, "SERVICE_JOB_NOT_FOUND")
    sign_in(manager, StaffRole.TECHNICIAN)
    assert outcome(manager.post(url(uuid4()), json=VALID)) == (404, "SERVICE_JOB_NOT_FOUND")
