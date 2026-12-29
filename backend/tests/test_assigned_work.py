"""Tests for M5-06 Technician Assigned Work & Visit Outcomes (KAN-288)."""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_assigned_work_repository,
    get_audit_log_repository,
    get_current_active_user,
    get_technician_repository,
)
from app.core.exceptions import BusinessRuleError
from app.core.rbac import StaffRole
from app.models.domain import appointment as appointment_table
from app.models.service_job import JobPriority, JobStatus, ServiceMode
from app.models.service_request import ServiceCategory
from app.repositories.assigned_work import (
    AssignedJobItem,
    InMemoryAssignedWorkRepository,
    SqlAlchemyAssignedWorkRepository,
    TechnicianVisitItem,
    VisitOutcomeStatus,
)
from app.repositories.assignments import AssignmentRole, AssignmentStatus
from app.repositories.staff_users import InMemoryAuditLogRepository, StaffUserRecord
from app.repositories.technicians import (
    InMemoryTechnicianRepository,
    SqlAlchemyTechnicianRepository,
)
from app.services.assigned_work import AssignedWorkService
from tests.conftest import TEST_STAFF_PASSWORD, USER_ID


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_assigned_work_and_outcome_require_technician_role(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    appt_id = uuid.uuid4()
    outcome_body = {"visit_status": "COMPLETED"}

    assert client.get("/api/v1/me/assigned-jobs").status_code == 401
    assert client.get("/api/v1/me/appointments").status_code == 401
    assert client.post(
        f"/api/v1/appointments/{appt_id}/outcome", json=outcome_body
    ).status_code == (401)

    for username in ("manager.user", "desk.user"):
        headers = _auth_header(client, username)
        assert client.get("/api/v1/me/assigned-jobs", headers=headers).status_code == 403
        assert client.get("/api/v1/me/appointments", headers=headers).status_code == 403
        assert (
            client.post(
                f"/api/v1/appointments/{appt_id}/outcome",
                headers=headers,
                json=outcome_body,
            ).status_code
            == 403
        )


def test_technician_sees_only_own_jobs_and_visits_and_records_outcome(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    technician_repo: InMemoryTechnicianRepository,
    assigned_work_repo: InMemoryAssignedWorkRepository,
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    now = datetime.now(UTC)
    tech_me = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    other_tech = technician_repo.create(
        user_id=seeded_staff_users["front_desk"].user_id,
        employee_code="TECH-002",
    )
    my_job_id = uuid.uuid4()
    other_job_id = uuid.uuid4()

    assigned_work_repo.seed_assigned_job(
        tech_me.technician_id,
        AssignedJobItem(
            assignment_id=uuid.uuid4(),
            job_id=my_job_id,
            job_number="JOB-000001",
            job_type=ServiceCategory.MOBILE_REPAIR,
            service_mode=ServiceMode.IN_STORE,
            priority=JobPriority.HIGH,
            current_status=JobStatus.ASSIGNED,
            assignment_role=AssignmentRole.PRIMARY,
            assignment_status=AssignmentStatus.ACTIVE,
            assigned_at=now,
            target_completion_at=now + timedelta(days=1),
            received_at=now - timedelta(hours=2),
            notes="Cracked display",
        ),
    )
    assigned_work_repo.seed_assigned_job(
        tech_me.technician_id,
        AssignedJobItem(
            assignment_id=uuid.uuid4(),
            job_id=uuid.uuid4(),
            job_number="JOB-000002",
            job_type=ServiceCategory.DTV_REPAIR,
            service_mode=ServiceMode.ON_SITE,
            priority=JobPriority.NORMAL,
            current_status=JobStatus.COMPLETED,
            assignment_role=AssignmentRole.PRIMARY,
            assignment_status=AssignmentStatus.COMPLETED,
            assigned_at=now - timedelta(days=3),
            target_completion_at=None,
            received_at=now - timedelta(days=4),
            notes=None,
        ),
    )
    assigned_work_repo.seed_assigned_job(
        other_tech.technician_id,
        AssignedJobItem(
            assignment_id=uuid.uuid4(),
            job_id=other_job_id,
            job_number="JOB-000003",
            job_type=ServiceCategory.FOUR_G_REPAIR,
            service_mode=ServiceMode.ON_SITE,
            priority=JobPriority.NORMAL,
            current_status=JobStatus.IN_PROGRESS,
            assignment_role=AssignmentRole.PRIMARY,
            assignment_status=AssignmentStatus.ACTIVE,
            assigned_at=now,
            target_completion_at=None,
            received_at=now - timedelta(hours=1),
            notes=None,
        ),
    )

    my_visit = TechnicianVisitItem(
        appointment_id=uuid.uuid4(),
        job_id=my_job_id,
        technician_id=tech_me.technician_id,
        scheduled_start=now + timedelta(hours=1),
        scheduled_end=now + timedelta(hours=3),
        actual_start=None,
        actual_end=None,
        visit_status="CONFIRMED",
        customer_confirmation_status="CONFIRMED",
        outcome_notes=None,
    )
    other_visit = TechnicianVisitItem(
        appointment_id=uuid.uuid4(),
        job_id=other_job_id,
        technician_id=other_tech.technician_id,
        scheduled_start=now + timedelta(hours=1),
        scheduled_end=now + timedelta(hours=3),
        actual_start=None,
        actual_end=None,
        visit_status="SCHEDULED",
        customer_confirmation_status="PENDING",
        outcome_notes=None,
    )
    assigned_work_repo.seed_visit(my_visit)
    assigned_work_repo.seed_visit(other_visit)

    headers = _auth_header(client, "tech.user")

    # Defaults to ACTIVE only -> sees 1 job, not completed job or other tech's job
    my_jobs = client.get("/api/v1/me/assigned-jobs", headers=headers)
    assert my_jobs.status_code == 200
    assert len(my_jobs.json()) == 1
    assert my_jobs.json()[0]["job_id"] == str(my_job_id)

    # Filter COMPLETED shows past assignment
    past_jobs = client.get(
        "/api/v1/me/assigned-jobs",
        headers=headers,
        params={"assignment_status": "COMPLETED"},
    )
    assert past_jobs.status_code == 200
    assert len(past_jobs.json()) == 1
    assert past_jobs.json()[0]["job_number"] == "JOB-000002"

    # Appointments scoped strictly to caller
    my_visits = client.get("/api/v1/me/appointments", headers=headers)
    assert my_visits.status_code == 200
    assert len(my_visits.json()) == 1
    assert my_visits.json()[0]["appointment_id"] == str(my_visit.appointment_id)

    # Recording outcome on another technician's appointment -> 403 VISIT_NOT_ASSIGNED
    forbidden = client.post(
        f"/api/v1/appointments/{other_visit.appointment_id}/outcome",
        headers=headers,
        json={"visit_status": "COMPLETED"},
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["code"] == "VISIT_NOT_ASSIGNED"

    # Invalid actual_end without actual_start -> 422
    bad_time = client.post(
        f"/api/v1/appointments/{my_visit.appointment_id}/outcome",
        headers=headers,
        json={
            "visit_status": "COMPLETED",
            "actual_end": (now + timedelta(hours=2)).isoformat(),
        },
    )
    assert bad_time.status_code == 422
    assert bad_time.json()["code"] == "INVALID_ACTUAL_TIME_RANGE"

    # Start visit (IN_PROGRESS), then complete it (COMPLETED)
    actual_start = now + timedelta(hours=1)
    started = client.post(
        f"/api/v1/appointments/{my_visit.appointment_id}/outcome",
        headers=headers,
        json={
            "visit_status": "IN_PROGRESS",
            "actual_start": actual_start.isoformat(),
        },
    )
    assert started.status_code == 200
    assert started.json()["visit_status"] == "IN_PROGRESS"

    completed = client.post(
        f"/api/v1/appointments/{my_visit.appointment_id}/outcome",
        headers=headers,
        json={
            "visit_status": "COMPLETED",
            "actual_end": (actual_start + timedelta(minutes=75)).isoformat(),
            "outcome_notes": "Dish aligned and signal verified.",
        },
    )
    assert completed.status_code == 200
    assert completed.json()["visit_status"] == "COMPLETED"
    assert completed.json()["outcome_notes"] == "Dish aligned and signal verified."

    # Terminal visit cannot accept further outcome updates -> 422
    reopen = client.post(
        f"/api/v1/appointments/{my_visit.appointment_id}/outcome",
        headers=headers,
        json={"visit_status": "MISSED"},
    )
    assert reopen.status_code == 422
    assert reopen.json()["code"] == "INVALID_VISIT_STATUS"
    assert len(audit_log_repo.list_entries(entity_type="appointment")) == 2


def test_technician_without_profile_gets_404(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    headers = _auth_header(client, "tech.user")
    resp = client.get("/api/v1/me/assigned-jobs", headers=headers)
    assert resp.status_code == 404
    assert resp.json()["code"] == "TECHNICIAN_NOT_FOUND"


def test_concurrent_visit_outcomes_allow_only_one_transition(
    seeded_staff_users: dict[str, StaffUserRecord],
    technician_repo: InMemoryTechnicianRepository,
    assigned_work_repo: InMemoryAssignedWorkRepository,
) -> None:
    tech_actor = seeded_staff_users["technician"]
    tech = technician_repo.create(user_id=tech_actor.user_id, employee_code="TECH-RACE")
    now = datetime.now(UTC)
    visit = TechnicianVisitItem(
        appointment_id=uuid.uuid4(),
        job_id=uuid.uuid4(),
        technician_id=tech.technician_id,
        scheduled_start=now + timedelta(hours=1),
        scheduled_end=now + timedelta(hours=2),
        actual_start=None,
        actual_end=None,
        visit_status="CONFIRMED",
        customer_confirmation_status="CONFIRMED",
        outcome_notes=None,
    )
    assigned_work_repo.seed_visit(visit)
    service = AssignedWorkService(
        work_repo=assigned_work_repo,
        technician_repo=technician_repo,
    )

    workers = 5
    barrier = threading.Barrier(workers)

    def _record(idx: int) -> TechnicianVisitItem | BusinessRuleError:
        barrier.wait()
        target = VisitOutcomeStatus.COMPLETED if idx % 2 == 0 else VisitOutcomeStatus.MISSED
        try:
            return service.record_visit_outcome(
                actor=tech_actor,
                appointment_id=visit.appointment_id,
                visit_status=target,
                actual_start=now + timedelta(hours=1)
                if target == VisitOutcomeStatus.COMPLETED
                else None,
                actual_end=now + timedelta(hours=2)
                if target == VisitOutcomeStatus.COMPLETED
                else None,
                outcome_notes=f"worker-{idx}",
            )
        except BusinessRuleError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_record, range(workers)))

    succeeded = [r for r in results if isinstance(r, TechnicianVisitItem)]
    rejected = [r for r in results if isinstance(r, BusinessRuleError)]
    assert len(succeeded) == 1
    assert len(rejected) == workers - 1
    assert all(exc.code == "INVALID_VISIT_STATUS" for exc in rejected)


# --- Live PostgreSQL 17 integration test (set RUN_DB_INTEGRATION_TESTS=1) ---


@pytest.mark.integration
def test_postgres_technician_assigned_jobs_and_outcome_flow(
    manager: TestClient,
    new_job: Callable[..., str],
    assign: Callable[..., str],
    engine: Engine,
) -> None:
    for dep in (
        get_assigned_work_repository,
        get_technician_repository,
        get_audit_log_repository,
    ):
        manager.app.dependency_overrides.pop(dep, None)

    job_id = new_job("ASSIGNED")
    tech_uid = USER_ID
    tech_id = assign(job_id, status="ACTIVE", user_id=tech_uid)
    tech_user = StaffUserRecord(
        user_id=tech_uid,
        full_name="Assigned Tech",
        email=f"tech.{tech_uid.hex[:6]}@silverline.example.com",
        username=f"tech.{tech_uid.hex[:6]}",
        password_hash="unused",
        phone=None,
        is_active=True,
        roles=(StaffRole.TECHNICIAN,),
        created_at=datetime.now(UTC),
    )

    now = datetime.now(UTC)
    with Session(engine) as session:
        appt_id = session.scalar(
            insert(appointment_table)
            .values(
                job_id=uuid.UUID(job_id),
                technician_id=uuid.UUID(tech_id),
                scheduled_by_user_id=USER_ID,
                scheduled_start=now + timedelta(hours=1),
                scheduled_end=now + timedelta(hours=2),
                visit_status="CONFIRMED",
                customer_confirmation_status="CONFIRMED",
            )
            .returning(appointment_table.c.appointment_id)
        )
        session.commit()

    manager.app.dependency_overrides[get_current_active_user] = lambda: tech_user

    jobs_resp = manager.get("/api/v1/me/assigned-jobs")
    assert jobs_resp.status_code == 200, jobs_resp.text
    assert [j["job_id"] for j in jobs_resp.json()] == [job_id]

    visits_resp = manager.get("/api/v1/me/appointments")
    assert visits_resp.status_code == 200, visits_resp.text
    assert [v["appointment_id"] for v in visits_resp.json()] == [str(appt_id)]

    outcome_resp = manager.post(
        f"/api/v1/appointments/{appt_id}/outcome",
        json={
            "visit_status": "COMPLETED",
            "actual_start": (now + timedelta(hours=1)).isoformat(),
            "actual_end": (now + timedelta(hours=2)).isoformat(),
            "outcome_notes": "Completed on site",
        },
    )
    assert outcome_resp.status_code == 200, outcome_resp.text
    assert outcome_resp.json()["visit_status"] == "COMPLETED"

    with Session(engine) as session:
        stored_status = session.execute(
            text("SELECT visit_status FROM appointment WHERE appointment_id = :aid"),
            {"aid": appt_id},
        ).scalar_one()
        assert stored_status == "COMPLETED"


@pytest.mark.integration
def test_postgres_concurrent_visit_outcomes_serialized(
    new_job: Callable[..., str],
    assign: Callable[..., str],
    engine: Engine,
) -> None:
    job_id = new_job("ASSIGNED")
    tech_uid = USER_ID
    tech_id = assign(job_id, status="ACTIVE", user_id=tech_uid)
    tech_user = StaffUserRecord(
        user_id=tech_uid,
        full_name="Assigned Tech",
        email=f"tech.{tech_uid.hex[:6]}@silverline.example.com",
        username=f"tech.{tech_uid.hex[:6]}",
        password_hash="unused",
        phone=None,
        is_active=True,
        roles=(StaffRole.TECHNICIAN,),
        created_at=datetime.now(UTC),
    )

    now = datetime.now(UTC)
    with Session(engine) as session:
        appt_id = session.scalar(
            insert(appointment_table)
            .values(
                job_id=uuid.UUID(job_id),
                technician_id=uuid.UUID(tech_id),
                scheduled_by_user_id=USER_ID,
                scheduled_start=now + timedelta(hours=1),
                scheduled_end=now + timedelta(hours=2),
                visit_status="CONFIRMED",
                customer_confirmation_status="CONFIRMED",
            )
            .returning(appointment_table.c.appointment_id)
        )
        session.commit()

    barrier = threading.Barrier(2)

    def _record(target: VisitOutcomeStatus) -> TechnicianVisitItem | BusinessRuleError:
        with Session(engine, autoflush=False, expire_on_commit=False) as db:
            service = AssignedWorkService(
                work_repo=SqlAlchemyAssignedWorkRepository(db),
                technician_repo=SqlAlchemyTechnicianRepository(db),
            )
            barrier.wait()
            try:
                return service.record_visit_outcome(
                    actor=tech_user,
                    appointment_id=appt_id,
                    visit_status=target,
                    actual_start=(
                        now + timedelta(hours=1) if target == VisitOutcomeStatus.COMPLETED else None
                    ),
                    actual_end=(
                        now + timedelta(hours=2) if target == VisitOutcomeStatus.COMPLETED else None
                    ),
                    outcome_notes=f"pg-{target.value}",
                )
            except BusinessRuleError as exc:
                return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_record, [VisitOutcomeStatus.COMPLETED, VisitOutcomeStatus.MISSED]))

    succeeded = [r for r in results if isinstance(r, TechnicianVisitItem)]
    rejected = [r for r in results if isinstance(r, BusinessRuleError)]
    assert len(succeeded) == 1
    assert len(rejected) == 1
    assert rejected[0].code == "INVALID_VISIT_STATUS"

    with Session(engine) as session:
        stored_status = session.execute(
            text("SELECT visit_status FROM appointment WHERE appointment_id = :aid"),
            {"aid": appt_id},
        ).scalar_one()
        assert stored_status == succeeded[0].visit_status
