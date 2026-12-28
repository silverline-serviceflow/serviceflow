"""Tests for M5-04 Technician Job Assignment Workflow (KAN-286, KAN-312..KAN-316)."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_assignment_repository,
    get_audit_log_repository,
    get_current_active_user,
    get_job_workflow_gateway,
    get_technician_repository,
)
from app.core.exceptions import ConflictError
from app.core.rbac import StaffRole
from app.models.domain import technician_assignment as assignment_table
from app.models.security import AppUser
from app.models.service_job import JobStatus
from app.repositories.assignments import (
    AssignmentRecord,
    AssignmentRole,
    AssignmentStatus,
    InMemoryAssignmentRepository,
    InMemoryJobWorkflowGateway,
)
from app.repositories.staff_users import InMemoryAuditLogRepository, StaffUserRecord
from app.repositories.technicians import EmploymentStatus, InMemoryTechnicianRepository
from app.services.assignments import AssignmentService
from tests.conftest import TEST_STAFF_PASSWORD, new_customer, sign_in


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_assignment_table_matches_approved_baseline_columns() -> None:
    assert set(assignment_table.c.keys()) == {
        "assignment_id",
        "job_id",
        "technician_id",
        "assigned_by_user_id",
        "assignment_role",
        "assignment_status",
        "assigned_at",
        "unassigned_at",
    }
    index_names = {idx.name for idx in assignment_table.indexes}
    assert "uq_active_job_technician" in index_names


@pytest.mark.parametrize("username", ["tech.user", "desk.user"])
def test_assignment_endpoints_require_manager_jobs_assign_permission(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    username: str,
) -> None:
    job_id = uuid.uuid4()
    assignment_id = uuid.uuid4()
    tech_id = uuid.uuid4()

    assert client.get(f"/api/v1/service-jobs/{job_id}/assignments").status_code == 401
    assert (
        client.post(
            f"/api/v1/service-jobs/{job_id}/assignments",
            json={"technician_id": str(tech_id)},
        ).status_code
        == 401
    )

    headers = _auth_header(client, username)
    assert (
        client.get(f"/api/v1/service-jobs/{job_id}/assignments", headers=headers).status_code == 403
    )
    assert (
        client.post(
            f"/api/v1/service-jobs/{job_id}/assignments",
            headers=headers,
            json={"technician_id": str(tech_id)},
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/service-jobs/{job_id}/assignments/{assignment_id}",
            headers=headers,
            json={"assignment_status": "CANCELLED"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/service-jobs/{job_id}/assignments/{assignment_id}/reassign",
            headers=headers,
            json={"new_technician_id": str(tech_id)},
        ).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/technicians/{tech_id}/assignments", headers=headers).status_code == 403
    )


def test_assign_to_approved_job_transitions_status_and_enforces_rules(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    technician_repo: InMemoryTechnicianRepository,
    job_gateway: InMemoryJobWorkflowGateway,
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_primary = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    tech_assistant = technician_repo.create(
        user_id=seeded_staff_users["front_desk"].user_id,
        employee_code="TECH-002",
    )
    inactive_tech = technician_repo.create(
        user_id=seeded_staff_users["inactive"].user_id,
        employee_code="TECH-003",
        employment_status=EmploymentStatus.ON_LEAVE,
    )

    # Non-APPROVED statuses rejected
    for blocked_status in (
        JobStatus.CREATED,
        JobStatus.AWAITING_CUSTOMER_APPROVAL,
        JobStatus.COMPLETED,
        JobStatus.CANCELLED,
        JobStatus.CLOSED,
    ):
        blocked_job = uuid.uuid4()
        job_gateway.seed_job(blocked_job, blocked_status)
        resp = client.post(
            f"/api/v1/service-jobs/{blocked_job}/assignments",
            headers=headers,
            json={"technician_id": str(tech_primary.technician_id)},
        )
        assert resp.status_code == 422
        assert resp.json()["code"] == "INVALID_JOB_STATUS"

    # Non-ACTIVE technician rejected
    job_id = uuid.uuid4()
    job_gateway.seed_job(job_id, JobStatus.APPROVED)
    bad_tech = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        json={"technician_id": str(inactive_tech.technician_id)},
    )
    assert bad_tech.status_code == 422
    assert bad_tech.json()["code"] == "TECHNICIAN_NOT_ACTIVE"

    # Missing job -> 404
    missing_job = client.post(
        f"/api/v1/service-jobs/{uuid.uuid4()}/assignments",
        headers=headers,
        json={"technician_id": str(tech_primary.technician_id)},
    )
    assert missing_job.status_code == 404
    assert missing_job.json()["code"] == "SERVICE_JOB_NOT_FOUND"

    # Assign PRIMARY to APPROVED job -> creates ACTIVE assignment + APPROVED -> ASSIGNED
    created = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        json={
            "technician_id": str(tech_primary.technician_id),
            "assignment_role": "PRIMARY",
            "change_note": "Assigned for mobile screen repair",
        },
    )
    assert created.status_code == 201
    primary_id = created.json()["assignment_id"]
    assert created.json()["assignment_status"] == "ACTIVE"
    assert created.json()["assignment_role"] == "PRIMARY"
    assert created.json()["unassigned_at"] is None
    assert job_gateway.get_job_status(job_id) == JobStatus.ASSIGNED
    assert len(job_gateway.status_history) == 1
    assert job_gateway.status_history[0][1] == JobStatus.APPROVED
    assert job_gateway.status_history[0][2] == JobStatus.ASSIGNED

    # Duplicate ACTIVE assignment rejected -> 409
    dup = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        json={
            "technician_id": str(tech_primary.technician_id),
            "assignment_role": "ASSISTANT",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "DUPLICATE_ACTIVE_ASSIGNMENT"

    # Second ACTIVE PRIMARY rejected -> 409
    second_primary = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        json={
            "technician_id": str(tech_assistant.technician_id),
            "assignment_role": "PRIMARY",
        },
    )
    assert second_primary.status_code == 409
    assert second_primary.json()["code"] == "PRIMARY_TECHNICIAN_ALREADY_ASSIGNED"

    # Adding ASSISTANT on already ASSIGNED job succeeds without re-firing status change
    assistant = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        json={
            "technician_id": str(tech_assistant.technician_id),
            "assignment_role": "ASSISTANT",
        },
    )
    assert assistant.status_code == 201
    assert len(job_gateway.status_history) == 1

    # List by job and by technician
    by_job = client.get(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        params={"assignment_status": "ACTIVE"},
    )
    assert by_job.status_code == 200
    assert len(by_job.json()) == 2

    by_tech = client.get(
        f"/api/v1/technicians/{tech_primary.technician_id}/assignments",
        headers=headers,
    )
    assert by_tech.status_code == 200
    assert len(by_tech.json()) == 1
    assert by_tech.json()[0]["assignment_id"] == primary_id

    assert len(audit_log_repo.list_entries(entity_type="technician_assignment")) == 2


def test_update_and_reassign_assignment_lifecycle(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    technician_repo: InMemoryTechnicianRepository,
    job_gateway: InMemoryJobWorkflowGateway,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_a = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    tech_b = technician_repo.create(
        user_id=seeded_staff_users["front_desk"].user_id,
        employee_code="TECH-002",
    )
    job_id = uuid.uuid4()
    job_gateway.seed_job(job_id, JobStatus.APPROVED)

    created = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        json={"technician_id": str(tech_a.technician_id)},
    )
    assert created.status_code == 201
    assign_id = created.json()["assignment_id"]

    # Empty update rejected
    empty = client.patch(
        f"/api/v1/service-jobs/{job_id}/assignments/{assign_id}",
        headers=headers,
        json={},
    )
    assert empty.status_code == 422
    assert empty.json()["code"] == "EMPTY_UPDATE"

    # Reassigning to same technician rejected
    same = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments/{assign_id}/reassign",
        headers=headers,
        json={"new_technician_id": str(tech_a.technician_id)},
    )
    assert same.status_code == 422
    assert same.json()["code"] == "SAME_TECHNICIAN_REASSIGN"

    # Reassign to tech_b cancels old assignment and activates tech_b
    reassigned = client.post(
        f"/api/v1/service-jobs/{job_id}/assignments/{assign_id}/reassign",
        headers=headers,
        json={"new_technician_id": str(tech_b.technician_id)},
    )
    assert reassigned.status_code == 201
    new_assign_id = reassigned.json()["assignment_id"]
    assert reassigned.json()["technician_id"] == str(tech_b.technician_id)
    assert reassigned.json()["assignment_role"] == "PRIMARY"
    assert reassigned.json()["assignment_status"] == "ACTIVE"

    cancelled_list = client.get(
        f"/api/v1/service-jobs/{job_id}/assignments",
        headers=headers,
        params={"assignment_status": "CANCELLED"},
    )
    assert cancelled_list.status_code == 200
    assert len(cancelled_list.json()) == 1
    assert cancelled_list.json()[0]["assignment_id"] == assign_id
    assert cancelled_list.json()[0]["unassigned_at"] is not None

    # Cannot reopen a CANCELLED assignment
    reopen = client.patch(
        f"/api/v1/service-jobs/{job_id}/assignments/{assign_id}",
        headers=headers,
        json={"assignment_status": "ACTIVE"},
    )
    assert reopen.status_code == 422
    assert reopen.json()["code"] == "INVALID_ASSIGNMENT_STATUS"

    # Complete active assignment sets unassigned_at
    completed = client.patch(
        f"/api/v1/service-jobs/{job_id}/assignments/{new_assign_id}",
        headers=headers,
        json={"assignment_status": "COMPLETED"},
    )
    assert completed.status_code == 200
    assert completed.json()["assignment_status"] == "COMPLETED"
    assert completed.json()["unassigned_at"] is not None


def test_concurrent_assignments_allow_only_one_active_primary(
    technician_repo: InMemoryTechnicianRepository,
    assignment_repo: InMemoryAssignmentRepository,
    job_gateway: InMemoryJobWorkflowGateway,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    tech_a = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    job_id = uuid.uuid4()
    job_gateway.seed_job(job_id, JobStatus.APPROVED)
    service = AssignmentService(
        assignment_repo=assignment_repo,
        technician_repo=technician_repo,
        job_gateway=job_gateway,
    )

    workers = 4
    barrier = threading.Barrier(workers)

    def _assign(_: int) -> AssignmentRecord | ConflictError:
        barrier.wait()
        try:
            return service.assign_technician(
                actor=manager,
                job_id=job_id,
                technician_id=tech_a.technician_id,
                assignment_role=AssignmentRole.PRIMARY,
            )
        except ConflictError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_assign, range(workers)))

    created = [r for r in results if isinstance(r, AssignmentRecord)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(created) == 1
    assert len(conflicts) == workers - 1
    assert len(assignment_repo.list_for_job(job_id, assignment_status=AssignmentStatus.ACTIVE)) == 1


# --- Live PostgreSQL 17 integration tests (set RUN_DB_INTEGRATION_TESTS=1) ---


@pytest.fixture()
def pg_assignment_client(db_client: TestClient, engine: Engine) -> TestClient:
    """Use real SQLAlchemy repositories + ServiceJobService against PostgreSQL 17."""
    for dep in (
        get_assignment_repository,
        get_job_workflow_gateway,
        get_technician_repository,
        get_audit_log_repository,
    ):
        db_client.app.dependency_overrides.pop(dep, None)
    sign_in(db_client, StaffRole.MANAGER)
    return db_client


def _create_approved_pg_job(client: TestClient, phone: str) -> str:
    customer_id = new_customer(client, phone)
    req_resp = client.post(
        "/api/v1/service-requests",
        json={
            "customer_id": customer_id,
            "service_category": "MOBILE_REPAIR",
            "request_channel": "WALK_IN",
            "reported_issue": "Screen replacement",
        },
    )
    assert req_resp.status_code == 201, req_resp.text
    request_id = req_resp.json()["request_id"]
    job_resp = client.post(
        f"/api/v1/service-requests/{request_id}/jobs",
        json={"job_type": "MOBILE_REPAIR", "service_mode": "IN_STORE"},
    )
    assert job_resp.status_code == 201, job_resp.text
    job_id = job_resp.json()["job_id"]
    approve_resp = client.patch(
        f"/api/v1/service-jobs/{job_id}/status",
        json={"new_status": "APPROVED"},
    )
    assert approve_resp.status_code == 200, approve_resp.text
    return job_id


def _create_pg_staff_and_tech(
    client: TestClient, engine: Engine, username: str, employee_code: str
) -> tuple[StaffUserRecord, str]:
    user_id = uuid.uuid4()
    with Session(engine) as session:
        session.add(
            AppUser(
                user_id=user_id,
                full_name=f"Tech {employee_code}",
                email=f"{username}@silverline.example.com",
                username=username,
                password_hash="unused",
                is_active=True,
            )
        )
        session.commit()
    with Session(engine) as session:
        session.execute(
            text(
                "INSERT INTO technician (user_id, employee_code, employment_status) "
                "VALUES (:uid, :code, 'ACTIVE')"
            ),
            {"uid": user_id, "code": employee_code},
        )
        tech_id = session.execute(
            text("SELECT technician_id FROM technician WHERE user_id = :uid"),
            {"uid": user_id},
        ).scalar_one()
        session.commit()
    record = StaffUserRecord(
        user_id=user_id,
        full_name=f"Tech {employee_code}",
        email=f"{username}@silverline.example.com",
        username=username,
        password_hash="unused",
        phone=None,
        is_active=True,
        roles=(StaffRole.TECHNICIAN,),
        created_at=datetime.now(UTC),
    )
    return record, str(tech_id)


@pytest.mark.integration
def test_postgres_assign_transitions_job_and_grants_technician_access(
    pg_assignment_client: TestClient,
    engine: Engine,
) -> None:
    job_id = _create_approved_pg_job(pg_assignment_client, "0771234567")
    tech_user_a, tech_id_a = _create_pg_staff_and_tech(
        pg_assignment_client, engine, f"tech.a.{uuid.uuid4().hex[:6]}", f"T-{uuid.uuid4().hex[:6]}"
    )
    tech_user_b, tech_id_b = _create_pg_staff_and_tech(
        pg_assignment_client, engine, f"tech.b.{uuid.uuid4().hex[:6]}", f"T-{uuid.uuid4().hex[:6]}"
    )

    # Manager assigns Tech A -> APPROVED becomes ASSIGNED atomically with status history
    assign_resp = pg_assignment_client.post(
        f"/api/v1/service-jobs/{job_id}/assignments",
        json={"technician_id": tech_id_a, "change_note": "Assign primary tech"},
    )
    assert assign_resp.status_code == 201, assign_resp.text
    assignment_id = assign_resp.json()["assignment_id"]

    job_resp = pg_assignment_client.get(f"/api/v1/service-jobs/{job_id}")
    assert job_resp.status_code == 200
    assert job_resp.json()["current_status"] == "ASSIGNED"

    history_resp = pg_assignment_client.get(f"/api/v1/service-jobs/{job_id}/status-history")
    assert history_resp.status_code == 200
    latest = history_resp.json()["items"][0]
    assert latest["previous_status"] == "APPROVED"
    assert latest["new_status"] == "ASSIGNED"

    # Partial unique index rejects duplicate ACTIVE row directly in PostgreSQL
    with Session(engine) as session, pytest.raises(IntegrityError):
        session.execute(
            text(
                "INSERT INTO technician_assignment "
                "(job_id, technician_id, assigned_by_user_id, assignment_role, assignment_status) "
                "VALUES (:jid, :tid, :uid, 'ASSISTANT', 'ACTIVE')"
            ),
            {
                "jid": uuid.UUID(job_id),
                "tid": uuid.UUID(tech_id_a),
                "uid": tech_user_a.user_id,
            },
        )
        session.commit()

    # Tech A (actively assigned) CAN advance job status to IN_PROGRESS!
    pg_assignment_client.app.dependency_overrides[get_current_active_user] = lambda: tech_user_a
    start_resp = pg_assignment_client.patch(
        f"/api/v1/service-jobs/{job_id}/status",
        json={"new_status": "IN_PROGRESS"},
    )
    assert start_resp.status_code == 200, start_resp.text
    assert start_resp.json()["current_status"] == "IN_PROGRESS"

    # Manager reassigns Tech A -> Tech B
    sign_in(pg_assignment_client, StaffRole.MANAGER)
    reassign_resp = pg_assignment_client.post(
        f"/api/v1/service-jobs/{job_id}/assignments/{assignment_id}/reassign",
        json={"new_technician_id": tech_id_b},
    )
    assert reassign_resp.status_code == 201, reassign_resp.text

    # Old Tech A now loses access (403 JOB_NOT_ASSIGNED), new Tech B CAN complete job!
    pg_assignment_client.app.dependency_overrides[get_current_active_user] = lambda: tech_user_a
    denied_resp = pg_assignment_client.patch(
        f"/api/v1/service-jobs/{job_id}/status",
        json={"new_status": "COMPLETED"},
    )
    assert denied_resp.status_code == 403
    assert denied_resp.json()["code"] == "JOB_NOT_ASSIGNED"

    pg_assignment_client.app.dependency_overrides[get_current_active_user] = lambda: tech_user_b
    # M4-07: the work performed must be recorded before a job can be completed.
    work_resp = pg_assignment_client.post(
        f"/api/v1/service-jobs/{job_id}/diagnosis",
        json={"findings": "Cracked screen", "work_performed": "Replaced screen"},
    )
    assert work_resp.status_code == 201, work_resp.text
    done_resp = pg_assignment_client.patch(
        f"/api/v1/service-jobs/{job_id}/status",
        json={"new_status": "COMPLETED"},
    )
    assert done_resp.status_code == 200, done_resp.text
    assert done_resp.json()["current_status"] == "COMPLETED"
