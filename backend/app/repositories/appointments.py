"""Repository protocols and adapters for field-service appointments (M5-05 / KAN-287).

Maps directly to the approved `appointment` table in `app.models.domain`.
No schema or Alembic migration changes are required for M5-05.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from sqlalchemy import RowMapping, and_, insert, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.domain import appointment as appointment_table
from app.models.domain import technician as technician_table
from app.models.service_job import JobStatus
from app.repositories.service_job import ServiceJobRepository


class VisitStatus(StrEnum):
    """Lifecycle status of a scheduled field-service visit."""

    SCHEDULED = "SCHEDULED"
    CONFIRMED = "CONFIRMED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    MISSED = "MISSED"


class CustomerConfirmationStatus(StrEnum):
    """Customer confirmation state for a scheduled visit."""

    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    DECLINED = "DECLINED"
    NOT_REQUIRED = "NOT_REQUIRED"


_NON_BLOCKING_VISIT_STATUSES = frozenset({VisitStatus.CANCELLED, VisitStatus.MISSED})


@dataclass(frozen=True, slots=True)
class AppointmentRecord:
    """Domain record mirroring the `appointment` table."""

    appointment_id: uuid.UUID
    job_id: uuid.UUID
    technician_id: uuid.UUID
    scheduled_by_user_id: uuid.UUID
    scheduled_start: datetime
    scheduled_end: datetime
    actual_start: datetime | None
    actual_end: datetime | None
    visit_status: VisitStatus
    customer_confirmation_status: CustomerConfirmationStatus
    outcome_notes: str | None


def appointments_overlap(
    start_a: datetime,
    end_a: datetime,
    start_b: datetime,
    end_b: datetime,
) -> bool:
    """Return True when two half-open [start, end) appointment intervals overlap."""
    return start_a < end_b and start_b < end_a


def _ensure_no_conflict(
    existing_records: list[AppointmentRecord],
    *,
    scheduled_start: datetime,
    scheduled_end: datetime,
    exclude_appointment_id: uuid.UUID | None = None,
) -> None:
    for item in existing_records:
        if exclude_appointment_id is not None and item.appointment_id == exclude_appointment_id:
            continue
        if item.visit_status in _NON_BLOCKING_VISIT_STATUSES:
            continue
        if appointments_overlap(
            scheduled_start,
            scheduled_end,
            item.scheduled_start,
            item.scheduled_end,
        ):
            raise ConflictError(
                "Technician already has an overlapping appointment in this time slot.",
                code="APPOINTMENT_CONFLICT",
            )


class JobLookupGateway(Protocol):
    """Read-only boundary checking service job existence and status for M5-05."""

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        """Return the current JobStatus, or None if the job does not exist."""


class InMemoryJobLookupGateway:
    """Thread-safe in-memory JobLookupGateway for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._statuses: dict[uuid.UUID, JobStatus] = {}

    def seed_job(self, job_id: uuid.UUID, status: JobStatus) -> None:
        with self._lock:
            self._statuses[job_id] = status

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        with self._lock:
            return self._statuses.get(job_id)


class SqlAlchemyJobLookupGateway:
    """PostgreSQL read-only lookup bound to `service_job`."""

    def __init__(self, db: Session) -> None:
        self._jobs = ServiceJobRepository(db)

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        job = self._jobs.get(job_id)
        return JobStatus(job.current_status) if job is not None else None


class AppointmentRepository(Protocol):
    """Persistence contract for field-service appointments (M5-05)."""

    def get_by_id(self, appointment_id: uuid.UUID) -> AppointmentRecord | None:
        """Fetch an appointment by UUID."""

    def list_appointments(
        self,
        *,
        job_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        visit_status: VisitStatus | None = None,
        customer_confirmation_status: CustomerConfirmationStatus | None = None,
        scheduled_from: datetime | None = None,
        scheduled_to: datetime | None = None,
    ) -> list[AppointmentRecord]:
        """List appointments matching optional filters ordered chronologically."""

    def create(
        self,
        *,
        job_id: uuid.UUID,
        technician_id: uuid.UUID,
        scheduled_by_user_id: uuid.UUID,
        scheduled_start: datetime,
        scheduled_end: datetime,
        visit_status: VisitStatus = VisitStatus.SCHEDULED,
        customer_confirmation_status: CustomerConfirmationStatus = (
            CustomerConfirmationStatus.PENDING
        ),
        outcome_notes: str | None = None,
    ) -> AppointmentRecord:
        """Atomically create a non-overlapping appointment for a technician."""

    def update(
        self,
        appointment_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
        scheduled_start: datetime,
        scheduled_end: datetime,
        actual_start: datetime | None,
        actual_end: datetime | None,
        visit_status: VisitStatus,
        customer_confirmation_status: CustomerConfirmationStatus,
        outcome_notes: str | None,
    ) -> AppointmentRecord | None:
        """Atomically update an appointment, re-checking conflicts when active."""


class InMemoryAppointmentRepository:
    """Thread-safe in-memory AppointmentRepository for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[uuid.UUID, AppointmentRecord] = {}

    def get_by_id(self, appointment_id: uuid.UUID) -> AppointmentRecord | None:
        with self._lock:
            return self._records.get(appointment_id)

    def list_appointments(
        self,
        *,
        job_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        visit_status: VisitStatus | None = None,
        customer_confirmation_status: CustomerConfirmationStatus | None = None,
        scheduled_from: datetime | None = None,
        scheduled_to: datetime | None = None,
    ) -> list[AppointmentRecord]:
        with self._lock:
            items = list(self._records.values())
        if job_id is not None:
            items = [r for r in items if r.job_id == job_id]
        if technician_id is not None:
            items = [r for r in items if r.technician_id == technician_id]
        if visit_status is not None:
            items = [r for r in items if r.visit_status == visit_status]
        if customer_confirmation_status is not None:
            items = [
                r for r in items if r.customer_confirmation_status == customer_confirmation_status
            ]
        if scheduled_from is not None:
            items = [r for r in items if r.scheduled_end > scheduled_from]
        if scheduled_to is not None:
            items = [r for r in items if r.scheduled_start < scheduled_to]
        items.sort(key=lambda r: (r.scheduled_start, str(r.appointment_id)))
        return items

    def create(
        self,
        *,
        job_id: uuid.UUID,
        technician_id: uuid.UUID,
        scheduled_by_user_id: uuid.UUID,
        scheduled_start: datetime,
        scheduled_end: datetime,
        visit_status: VisitStatus = VisitStatus.SCHEDULED,
        customer_confirmation_status: CustomerConfirmationStatus = (
            CustomerConfirmationStatus.PENDING
        ),
        outcome_notes: str | None = None,
    ) -> AppointmentRecord:
        with self._lock:
            existing = [r for r in self._records.values() if r.technician_id == technician_id]
            _ensure_no_conflict(
                existing,
                scheduled_start=scheduled_start,
                scheduled_end=scheduled_end,
            )
            record = AppointmentRecord(
                appointment_id=uuid.uuid4(),
                job_id=job_id,
                technician_id=technician_id,
                scheduled_by_user_id=scheduled_by_user_id,
                scheduled_start=scheduled_start,
                scheduled_end=scheduled_end,
                actual_start=None,
                actual_end=None,
                visit_status=visit_status,
                customer_confirmation_status=customer_confirmation_status,
                outcome_notes=outcome_notes,
            )
            self._records[record.appointment_id] = record
            return record

    def update(
        self,
        appointment_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
        scheduled_start: datetime,
        scheduled_end: datetime,
        actual_start: datetime | None,
        actual_end: datetime | None,
        visit_status: VisitStatus,
        customer_confirmation_status: CustomerConfirmationStatus,
        outcome_notes: str | None,
    ) -> AppointmentRecord | None:
        with self._lock:
            existing = self._records.get(appointment_id)
            if existing is None:
                return None
            target_tech_id = technician_id if technician_id is not None else existing.technician_id
            if visit_status not in _NON_BLOCKING_VISIT_STATUSES:
                siblings = [r for r in self._records.values() if r.technician_id == target_tech_id]
                _ensure_no_conflict(
                    siblings,
                    scheduled_start=scheduled_start,
                    scheduled_end=scheduled_end,
                    exclude_appointment_id=appointment_id,
                )
            updated = replace(
                existing,
                technician_id=target_tech_id,
                scheduled_start=scheduled_start,
                scheduled_end=scheduled_end,
                actual_start=actual_start,
                actual_end=actual_end,
                visit_status=visit_status,
                customer_confirmation_status=customer_confirmation_status,
                outcome_notes=outcome_notes,
            )
            self._records[appointment_id] = updated
            return updated


def _row_to_record(row: RowMapping) -> AppointmentRecord:
    return AppointmentRecord(
        appointment_id=row["appointment_id"],
        job_id=row["job_id"],
        technician_id=row["technician_id"],
        scheduled_by_user_id=row["scheduled_by_user_id"],
        scheduled_start=row["scheduled_start"],
        scheduled_end=row["scheduled_end"],
        actual_start=row["actual_start"],
        actual_end=row["actual_end"],
        visit_status=VisitStatus(row["visit_status"]),
        customer_confirmation_status=CustomerConfirmationStatus(
            row["customer_confirmation_status"]
        ),
        outcome_notes=row["outcome_notes"],
    )


class SqlAlchemyAppointmentRepository:
    """PostgreSQL SQLAlchemy repository bound to approved `appointment` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _lock_technician_row(self, technician_id: uuid.UUID) -> bool:
        """Serialize concurrent appointment writes per technician using `FOR UPDATE`."""
        stmt = (
            select(technician_table.c.technician_id)
            .where(technician_table.c.technician_id == technician_id)
            .with_for_update()
        )
        return self._db.execute(stmt).scalar_one_or_none() is not None

    def _list_blocking_for_technician_in_tx(
        self,
        technician_id: uuid.UUID,
        scheduled_start: datetime,
        scheduled_end: datetime,
    ) -> list[AppointmentRecord]:
        stmt = select(appointment_table).where(
            and_(
                appointment_table.c.technician_id == technician_id,
                appointment_table.c.visit_status.not_in(
                    [s.value for s in _NON_BLOCKING_VISIT_STATUSES]
                ),
                appointment_table.c.scheduled_start < scheduled_end,
                appointment_table.c.scheduled_end > scheduled_start,
            )
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def get_by_id(self, appointment_id: uuid.UUID) -> AppointmentRecord | None:
        stmt = select(appointment_table).where(appointment_table.c.appointment_id == appointment_id)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def list_appointments(
        self,
        *,
        job_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        visit_status: VisitStatus | None = None,
        customer_confirmation_status: CustomerConfirmationStatus | None = None,
        scheduled_from: datetime | None = None,
        scheduled_to: datetime | None = None,
    ) -> list[AppointmentRecord]:
        filters = []
        if job_id is not None:
            filters.append(appointment_table.c.job_id == job_id)
        if technician_id is not None:
            filters.append(appointment_table.c.technician_id == technician_id)
        if visit_status is not None:
            filters.append(appointment_table.c.visit_status == visit_status.value)
        if customer_confirmation_status is not None:
            filters.append(
                appointment_table.c.customer_confirmation_status
                == customer_confirmation_status.value
            )
        if scheduled_from is not None:
            filters.append(appointment_table.c.scheduled_end > scheduled_from)
        if scheduled_to is not None:
            filters.append(appointment_table.c.scheduled_start < scheduled_to)
        stmt = (
            select(appointment_table)
            .where(and_(*filters) if filters else True)
            .order_by(appointment_table.c.scheduled_start.asc(), appointment_table.c.appointment_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def create(
        self,
        *,
        job_id: uuid.UUID,
        technician_id: uuid.UUID,
        scheduled_by_user_id: uuid.UUID,
        scheduled_start: datetime,
        scheduled_end: datetime,
        visit_status: VisitStatus = VisitStatus.SCHEDULED,
        customer_confirmation_status: CustomerConfirmationStatus = (
            CustomerConfirmationStatus.PENDING
        ),
        outcome_notes: str | None = None,
    ) -> AppointmentRecord:
        try:
            if not self._lock_technician_row(technician_id):
                raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
            existing = self._list_blocking_for_technician_in_tx(
                technician_id,
                scheduled_start,
                scheduled_end,
            )
            _ensure_no_conflict(
                existing,
                scheduled_start=scheduled_start,
                scheduled_end=scheduled_end,
            )
            stmt = (
                insert(appointment_table)
                .values(
                    job_id=job_id,
                    technician_id=technician_id,
                    scheduled_by_user_id=scheduled_by_user_id,
                    scheduled_start=scheduled_start,
                    scheduled_end=scheduled_end,
                    actual_start=None,
                    actual_end=None,
                    visit_status=visit_status.value,
                    customer_confirmation_status=customer_confirmation_status.value,
                    outcome_notes=outcome_notes,
                )
                .returning(*appointment_table.c)
            )
            row = self._db.execute(stmt).mappings().one()
            record = _row_to_record(row)
            self._db.commit()
            return record
        except Exception:
            self._db.rollback()
            raise

    def update(
        self,
        appointment_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
        scheduled_start: datetime,
        scheduled_end: datetime,
        actual_start: datetime | None,
        actual_end: datetime | None,
        visit_status: VisitStatus,
        customer_confirmation_status: CustomerConfirmationStatus,
        outcome_notes: str | None,
    ) -> AppointmentRecord | None:
        try:
            owner_stmt = select(appointment_table.c.technician_id).where(
                appointment_table.c.appointment_id == appointment_id
            )
            current_tech_id = self._db.execute(owner_stmt).scalar_one_or_none()
            if current_tech_id is None:
                self._db.rollback()
                return None

            target_tech_id = technician_id if technician_id is not None else current_tech_id
            # Lock involved technician rows in deterministic UUID order to prevent deadlocks.
            for lock_id in sorted({current_tech_id, target_tech_id}):
                if not self._lock_technician_row(lock_id):
                    raise NotFoundError(
                        "Technician profile not found.", code="TECHNICIAN_NOT_FOUND"
                    )

            if visit_status not in _NON_BLOCKING_VISIT_STATUSES:
                conflicts = self._list_blocking_for_technician_in_tx(
                    target_tech_id,
                    scheduled_start,
                    scheduled_end,
                )
                _ensure_no_conflict(
                    conflicts,
                    scheduled_start=scheduled_start,
                    scheduled_end=scheduled_end,
                    exclude_appointment_id=appointment_id,
                )

            stmt = (
                update(appointment_table)
                .where(appointment_table.c.appointment_id == appointment_id)
                .values(
                    technician_id=target_tech_id,
                    scheduled_start=scheduled_start,
                    scheduled_end=scheduled_end,
                    actual_start=actual_start,
                    actual_end=actual_end,
                    visit_status=visit_status.value,
                    customer_confirmation_status=customer_confirmation_status.value,
                    outcome_notes=outcome_notes,
                )
                .returning(*appointment_table.c)
            )
            row = self._db.execute(stmt).mappings().first()
            if row is None:
                self._db.rollback()
                return None
            record = _row_to_record(row)
            self._db.commit()
            return record
        except Exception:
            self._db.rollback()
            raise
