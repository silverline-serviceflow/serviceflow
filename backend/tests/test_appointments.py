"""Tests for M5-05 Field-Service Appointment Scheduling (KAN-287, KAN-317..KAN-322)."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_appointment_repository,
    get_audit_log_repository,
    get_availability_repository,
    get_job_lookup_gateway,
    get_technician_repository,
)
from app.core.exceptions import ConflictError
from app.core.rbac import StaffRole
from app.models.domain import appointment as appointment_table
from app.models.security import AppUser
from app.models.service_job import JobStatus
from app.repositories.appointments import (
    AppointmentRecord,
    InMemoryAppointmentRepository,
    InMemoryJobLookupGateway,
)
from app.repositories.availability import InMemoryAvailabilityRepository
from app.repositories.staff_users import InMemoryAuditLogRepository, StaffUserRecord
from app.repositories.technicians import EmploymentStatus, InMemoryTechnicianRepository
from app.services.appointments import AppointmentService
from tests.conftest import TEST_STAFF_PASSWORD, new_customer, sign_in


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_appointment_table_matches_approved_baseline_columns() -> None:
    assert set(appointment_table.c.keys()) == {
        "appointment_id",
        "job_id",
        "technician_id",
        "scheduled_by_user_id",
        "scheduled_start",
        "scheduled_end",
        "actual_start",
        "actual_end",
        "visit_status",
        "customer_confirmation_status",
        "outcome_notes",
    }


def test_appointment_authorization_rules(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    appt_id = uuid.uuid4()
    tech_id = uuid.uuid4()
    payload = {
        "job_id": str(uuid.uuid4()),
        "technician_id": str(tech_id),
        "scheduled_start": "2026-06-01T09:00:00Z",
        "scheduled_end": "2026-06-01T11:00:00Z",
    }

    assert client.get("/api/v1/appointments").status_code == 401
    assert client.post("/api/v1/appointments", json=payload).status_code == 401

    tech_headers = _auth_header(client, "tech.user")
    assert client.get("/api/v1/appointments", headers=tech_headers).status_code == 403
    assert (
        client.post("/api/v1/appointments", headers=tech_headers, json=payload).status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/appointments/{appt_id}",
            headers=tech_headers,
            json={"visit_status": "CANCELLED"},
        ).status_code
        == 403
    )

    desk_headers = _auth_header(client, "desk.user")
    assert client.get("/api/v1/appointments", headers=desk_headers).status_code == 200
    assert (
        client.post("/api/v1/appointments", headers=desk_headers, json=payload).status_code == 403
    )
    assert (
        client.patch(
            f"/api/v1/appointments/{appt_id}",
            headers=desk_headers,
            json={"visit_status": "CANCELLED"},
        ).status_code
        == 403
    )


def test_appointment_lifecycle_conflict_and_availability_rules(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    technician_repo: InMemoryTechnicianRepository,
    availability_repo: InMemoryAvailabilityRepository,
    job_lookup_gateway: InMemoryJobLookupGateway,
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    inactive_tech = technician_repo.create(
        user_id=seeded_staff_users["inactive"].user_id,
        employee_code="TECH-002",
        employment_status=EmploymentStatus.INACTIVE,
    )
    # 2026-06-01 is a Monday (weekday() == 0). Shift: 09:00-13:00 UTC.
    availability_repo.create(
        technician_id=tech.technician_id,
        day_of_week=0,
        start_time=time(9, 0),
        end_time=time(13, 0),
        effective_from=date(2026, 1, 1),
    )
    job_id = uuid.uuid4()
    job_lookup_gateway.seed_job(job_id, JobStatus.ASSIGNED)
    closed_job = uuid.uuid4()
    job_lookup_gateway.seed_job(closed_job, JobStatus.CLOSED)

    # Terminal job rejected
    assert (
        client.post(
            "/api/v1/appointments",
            headers=headers,
            json={
                "job_id": str(closed_job),
                "technician_id": str(tech.technician_id),
                "scheduled_start": "2026-06-01T09:00:00Z",
                "scheduled_end": "2026-06-01T11:00:00Z",
            },
        ).status_code
        == 422
    )

    # Inactive technician rejected
    inactive_resp = client.post(
        "/api/v1/appointments",
        headers=headers,
        json={
            "job_id": str(job_id),
            "technician_id": str(inactive_tech.technician_id),
            "scheduled_start": "2026-06-01T09:00:00Z",
            "scheduled_end": "2026-06-01T11:00:00Z",
        },
    )
    assert inactive_resp.status_code == 422
    assert inactive_resp.json()["code"] == "TECHNICIAN_NOT_ACTIVE"

    # Outside shift rejected when enforce_availability=true
    unavail = client.post(
        "/api/v1/appointments",
        headers=headers,
        json={
            "job_id": str(job_id),
            "technician_id": str(tech.technician_id),
            "scheduled_start": "2026-06-01T14:00:00Z",
            "scheduled_end": "2026-06-01T16:00:00Z",
            "enforce_availability": True,
        },
    )
    assert unavail.status_code == 422
    assert unavail.json()["code"] == "TECHNICIAN_UNAVAILABLE"

    # Create first appointment inside shift
    first = client.post(
        "/api/v1/appointments",
        headers=headers,
        json={
            "job_id": str(job_id),
            "technician_id": str(tech.technician_id),
            "scheduled_start": "2026-06-01T09:00:00Z",
            "scheduled_end": "2026-06-01T11:00:00Z",
            "enforce_availability": True,
        },
    )
    assert first.status_code == 201
    first_id = first.json()["appointment_id"]
    assert first.json()["visit_status"] == "SCHEDULED"

    # Overlapping slot rejected -> 409
    overlap = client.post(
        "/api/v1/appointments",
        headers=headers,
        json={
            "job_id": str(job_id),
            "technician_id": str(tech.technician_id),
            "scheduled_start": "2026-06-01T10:30:00Z",
            "scheduled_end": "2026-06-01T12:00:00Z",
        },
    )
    assert overlap.status_code == 409
    assert overlap.json()["code"] == "APPOINTMENT_CONFLICT"

    # Back-to-back slot allowed -> 201
    second = client.post(
        "/api/v1/appointments",
        headers=headers,
        json={
            "job_id": str(job_id),
            "technician_id": str(tech.technician_id),
            "scheduled_start": "2026-06-01T11:00:00Z",
            "scheduled_end": "2026-06-01T13:00:00Z",
            "enforce_availability": True,
        },
    )
    assert second.status_code == 201
    second_id = second.json()["appointment_id"]

    # Invalid actual_end without actual_start rejected
    bad_actual = client.patch(
        f"/api/v1/appointments/{first_id}",
        headers=headers,
        json={"actual_end": "2026-06-01T11:00:00Z"},
    )
    assert bad_actual.status_code == 422
    assert bad_actual.json()["code"] == "INVALID_ACTUAL_TIME_RANGE"

    # Confirm and complete first appointment
    confirmed = client.patch(
        f"/api/v1/appointments/{first_id}",
        headers=headers,
        json={
            "visit_status": "CONFIRMED",
            "customer_confirmation_status": "CONFIRMED",
        },
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["visit_status"] == "CONFIRMED"

    # Cancelling second frees the 11:00-13:00 slot
    cancelled = client.patch(
        f"/api/v1/appointments/{second_id}",
        headers=headers,
        json={"visit_status": "CANCELLED", "outcome_notes": "Customer requested reschedule"},
    )
    assert cancelled.status_code == 200

    rebooked = client.post(
        "/api/v1/appointments",
        headers=headers,
        json={
            "job_id": str(job_id),
            "technician_id": str(tech.technician_id),
            "scheduled_start": "2026-06-01T11:00:00Z",
            "scheduled_end": "2026-06-01T13:00:00Z",
        },
    )
    assert rebooked.status_code == 201

    # Terminal visit cannot be modified
    blocked = client.patch(
        f"/api/v1/appointments/{second_id}",
        headers=headers,
        json={"visit_status": "SCHEDULED"},
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "INVALID_VISIT_STATUS"

    # Filter endpoints
    listed = client.get(
        f"/api/v1/technicians/{tech.technician_id}/appointments",
        headers=headers,
        params={"visit_status": "SCHEDULED"},
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert len(audit_log_repo.list_entries(entity_type="appointment")) == 5


def test_concurrent_appointments_allow_only_one(
    technician_repo: InMemoryTechnicianRepository,
    appointment_repo: InMemoryAppointmentRepository,
    job_lookup_gateway: InMemoryJobLookupGateway,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    tech = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    job_id = uuid.uuid4()
    job_lookup_gateway.seed_job(job_id, JobStatus.ASSIGNED)
    service = AppointmentService(
        appointment_repo=appointment_repo,
        technician_repo=technician_repo,
        job_gateway=job_lookup_gateway,
    )

    workers = 5
    barrier = threading.Barrier(workers)

    def _book(_: int) -> AppointmentRecord | ConflictError:
        barrier.wait()
        try:
            return service.create_appointment(
                actor=manager,
                job_id=job_id,
                technician_id=tech.technician_id,
                scheduled_start=datetime(2026, 6, 2, 9, 0, tzinfo=UTC),
                scheduled_end=datetime(2026, 6, 2, 11, 0, tzinfo=UTC),
            )
        except ConflictError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_book, range(workers)))

    created = [r for r in results if isinstance(r, AppointmentRecord)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(created) == 1
    assert len(conflicts) == workers - 1
    assert all(exc.code == "APPOINTMENT_CONFLICT" for exc in conflicts)


# --- Live PostgreSQL 17 integration test (set RUN_DB_INTEGRATION_TESTS=1) ---


@pytest.mark.integration
def test_postgres_appointment_create_conflict_and_cancel(
    db_client: TestClient,
    engine: Engine,
) -> None:
    for dep in (
        get_appointment_repository,
        get_availability_repository,
        get_job_lookup_gateway,
        get_technician_repository,
        get_audit_log_repository,
    ):
        db_client.app.dependency_overrides.pop(dep, None)
    sign_in(db_client, StaffRole.MANAGER)

    customer_id = new_customer(db_client, "0779876543")
    req = db_client.post(
        "/api/v1/service-requests",
        json={
            "customer_id": customer_id,
            "service_category": "DTV_INSTALLATION",
            "request_channel": "PHONE",
            "reported_issue": "Dish alignment visit",
            "service_address": "No 12, Galle Road, Colombo",
        },
    )
    assert req.status_code == 201, req.text
    job = db_client.post(
        f"/api/v1/service-requests/{req.json()['request_id']}/jobs",
        json={"job_type": "DTV_INSTALLATION", "service_mode": "ON_SITE"},
    )
    assert job.status_code == 201, job.text
    job_id = job.json()["job_id"]

    uid = uuid.uuid4()
    with Session(engine) as session:
        session.add(
            AppUser(
                user_id=uid,
                full_name="Field Tech",
                email=f"field.{uid.hex[:6]}@silverline.example.com",
                username=f"field.{uid.hex[:6]}",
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
            {"uid": uid, "code": f"FT-{uid.hex[:6]}"},
        )
        tech_id = str(
            session.execute(
                text("SELECT technician_id FROM technician WHERE user_id = :uid"),
                {"uid": uid},
            ).scalar_one()
        )
        session.commit()

    created = db_client.post(
        "/api/v1/appointments",
        json={
            "job_id": job_id,
            "technician_id": tech_id,
            "scheduled_start": "2026-07-01T09:00:00Z",
            "scheduled_end": "2026-07-01T11:00:00Z",
        },
    )
    assert created.status_code == 201, created.text
    appt_id = created.json()["appointment_id"]

    conflict = db_client.post(
        "/api/v1/appointments",
        json={
            "job_id": job_id,
            "technician_id": tech_id,
            "scheduled_start": "2026-07-01T10:00:00Z",
            "scheduled_end": "2026-07-01T12:00:00Z",
        },
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "APPOINTMENT_CONFLICT"

    cancel = db_client.patch(
        f"/api/v1/appointments/{appt_id}",
        json={"visit_status": "CANCELLED"},
    )
    assert cancel.status_code == 200, cancel.text

    rebook = db_client.post(
        "/api/v1/appointments",
        json={
            "job_id": job_id,
            "technician_id": tech_id,
            "scheduled_start": "2026-07-01T10:00:00Z",
            "scheduled_end": "2026-07-01T12:00:00Z",
        },
    )
    assert rebook.status_code == 201, rebook.text
