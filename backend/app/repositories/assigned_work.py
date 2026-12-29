"""Repository protocols and adapters for technician assigned work & visit outcomes (M5-06).

Maps directly to the approved `technician_assignment`, `service_job`, and `appointment`
tables in `app.models.domain`. No schema or Alembic migration changes are required.
"""

from __future__ import annotations

import contextlib
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from sqlalchemy import RowMapping, and_, select, update
from sqlalchemy.orm import Session

from app.models.domain import appointment as appointment_table
from app.models.domain import service_job as service_job_table
from app.models.domain import technician_assignment as assignment_table
from app.models.service_job import JobPriority, JobStatus, ServiceMode
from app.models.service_request import ServiceCategory
from app.repositories.assignments import AssignmentRole, AssignmentStatus


class VisitOutcomeStatus(StrEnum):
    """Permitted visit statuses recorded by an assigned field technician."""

    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    MISSED = "MISSED"


@dataclass(frozen=True, slots=True)
class AssignedJobItem:
    """Projection combining a technician's assignment with core job card details."""

    assignment_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    job_type: ServiceCategory
    service_mode: ServiceMode
    priority: JobPriority
    current_status: JobStatus
    assignment_role: AssignmentRole
    assignment_status: AssignmentStatus
    assigned_at: datetime
    target_completion_at: datetime | None
    received_at: datetime
    notes: str | None


@dataclass(frozen=True, slots=True)
class TechnicianVisitItem:
    """Appointment projection scoped to an assigned technician."""

    appointment_id: uuid.UUID
    job_id: uuid.UUID
    technician_id: uuid.UUID
    scheduled_start: datetime
    scheduled_end: datetime
    actual_start: datetime | None
    actual_end: datetime | None
    visit_status: str
    customer_confirmation_status: str
    outcome_notes: str | None


class AssignedWorkRepository(Protocol):
    """Persistence contract for technician self-scoped work queues and visit outcomes (M5-06)."""

    def list_assigned_jobs(
        self,
        technician_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = AssignmentStatus.ACTIVE,
        job_status: JobStatus | None = None,
    ) -> list[AssignedJobItem]:
        """List jobs assigned to the specified technician."""

    def list_technician_visits(
        self,
        technician_id: uuid.UUID,
        *,
        visit_status: str | None = None,
    ) -> list[TechnicianVisitItem]:
        """List scheduled visits belonging to the specified technician."""

    def atomic(self) -> contextlib.AbstractContextManager[None]:
        """Guard a lock-validate-update sequence against concurrent mutations."""

    def get_visit_by_id(self, appointment_id: uuid.UUID) -> TechnicianVisitItem | None:
        """Fetch an appointment row by UUID."""

    def lock_visit_by_id(self, appointment_id: uuid.UUID) -> TechnicianVisitItem | None:
        """Lock an appointment row for update and return its current snapshot."""

    def rollback(self) -> None:
        """Roll back the active transaction on validation failure to release row locks."""

    def record_visit_outcome(
        self,
        appointment_id: uuid.UUID,
        *,
        visit_status: VisitOutcomeStatus,
        actual_start: datetime | None,
        actual_end: datetime | None,
        outcome_notes: str | None,
    ) -> TechnicianVisitItem | None:
        """Persist actual timings, visit status, and outcome notes atomically."""


class InMemoryAssignedWorkRepository:
    """Thread-safe in-memory AssignedWorkRepository for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[uuid.UUID, list[tuple[uuid.UUID, AssignedJobItem]]] = {}
        self._visits: dict[uuid.UUID, TechnicianVisitItem] = {}

    @contextlib.contextmanager
    def atomic(self) -> Iterator[None]:
        with self._lock:
            yield

    def rollback(self) -> None:
        return None

    def seed_assigned_job(self, technician_id: uuid.UUID, item: AssignedJobItem) -> None:
        with self._lock:
            self._jobs.setdefault(technician_id, []).append((technician_id, item))

    def seed_visit(self, item: TechnicianVisitItem) -> None:
        with self._lock:
            self._visits[item.appointment_id] = item

    def list_assigned_jobs(
        self,
        technician_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = AssignmentStatus.ACTIVE,
        job_status: JobStatus | None = None,
    ) -> list[AssignedJobItem]:
        with self._lock:
            items = [item for _, item in self._jobs.get(technician_id, [])]
        if assignment_status is not None:
            items = [i for i in items if i.assignment_status == assignment_status]
        if job_status is not None:
            items = [i for i in items if i.current_status == job_status]
        items.sort(key=lambda i: (i.assigned_at, str(i.assignment_id)), reverse=True)
        return items

    def list_technician_visits(
        self,
        technician_id: uuid.UUID,
        *,
        visit_status: str | None = None,
    ) -> list[TechnicianVisitItem]:
        with self._lock:
            items = [v for v in self._visits.values() if v.technician_id == technician_id]
        if visit_status is not None:
            items = [v for v in items if v.visit_status == visit_status]
        items.sort(key=lambda v: (v.scheduled_start, str(v.appointment_id)))
        return items

    def get_visit_by_id(self, appointment_id: uuid.UUID) -> TechnicianVisitItem | None:
        with self._lock:
            return self._visits.get(appointment_id)

    def lock_visit_by_id(self, appointment_id: uuid.UUID) -> TechnicianVisitItem | None:
        with self._lock:
            return self._visits.get(appointment_id)

    def record_visit_outcome(
        self,
        appointment_id: uuid.UUID,
        *,
        visit_status: VisitOutcomeStatus,
        actual_start: datetime | None,
        actual_end: datetime | None,
        outcome_notes: str | None,
    ) -> TechnicianVisitItem | None:
        with self._lock:
            existing = self._visits.get(appointment_id)
            if existing is None:
                return None
            updated = replace(
                existing,
                visit_status=visit_status.value,
                actual_start=actual_start,
                actual_end=actual_end,
                outcome_notes=outcome_notes,
            )
            self._visits[appointment_id] = updated
            return updated


def _row_to_job(row: RowMapping) -> AssignedJobItem:
    return AssignedJobItem(
        assignment_id=row["assignment_id"],
        job_id=row["job_id"],
        job_number=row["job_number"],
        job_type=ServiceCategory(row["job_type"]),
        service_mode=ServiceMode(row["service_mode"]),
        priority=JobPriority(row["priority"]),
        current_status=JobStatus(row["current_status"]),
        assignment_role=AssignmentRole(row["assignment_role"]),
        assignment_status=AssignmentStatus(row["assignment_status"]),
        assigned_at=row["assigned_at"],
        target_completion_at=row["target_completion_at"],
        received_at=row["received_at"],
        notes=row["notes"],
    )


def _row_to_visit(row: RowMapping) -> TechnicianVisitItem:
    return TechnicianVisitItem(
        appointment_id=row["appointment_id"],
        job_id=row["job_id"],
        technician_id=row["technician_id"],
        scheduled_start=row["scheduled_start"],
        scheduled_end=row["scheduled_end"],
        actual_start=row["actual_start"],
        actual_end=row["actual_end"],
        visit_status=row["visit_status"],
        customer_confirmation_status=row["customer_confirmation_status"],
        outcome_notes=row["outcome_notes"],
    )


class SqlAlchemyAssignedWorkRepository:
    """PostgreSQL SQLAlchemy repository scoped to a technician's jobs and visits."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def list_assigned_jobs(
        self,
        technician_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = AssignmentStatus.ACTIVE,
        job_status: JobStatus | None = None,
    ) -> list[AssignedJobItem]:
        filters = [assignment_table.c.technician_id == technician_id]
        if assignment_status is not None:
            filters.append(assignment_table.c.assignment_status == assignment_status.value)
        if job_status is not None:
            filters.append(service_job_table.c.current_status == job_status.value)

        stmt = (
            select(
                assignment_table.c.assignment_id,
                assignment_table.c.job_id,
                assignment_table.c.assignment_role,
                assignment_table.c.assignment_status,
                assignment_table.c.assigned_at,
                service_job_table.c.job_number,
                service_job_table.c.job_type,
                service_job_table.c.service_mode,
                service_job_table.c.priority,
                service_job_table.c.current_status,
                service_job_table.c.target_completion_at,
                service_job_table.c.received_at,
                service_job_table.c.notes,
            )
            .select_from(
                assignment_table.join(
                    service_job_table,
                    assignment_table.c.job_id == service_job_table.c.job_id,
                )
            )
            .where(and_(*filters))
            .order_by(assignment_table.c.assigned_at.desc(), assignment_table.c.assignment_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_job(row) for row in rows]

    def list_technician_visits(
        self,
        technician_id: uuid.UUID,
        *,
        visit_status: str | None = None,
    ) -> list[TechnicianVisitItem]:
        filters = [appointment_table.c.technician_id == technician_id]
        if visit_status is not None:
            filters.append(appointment_table.c.visit_status == visit_status)
        stmt = (
            select(appointment_table)
            .where(and_(*filters))
            .order_by(appointment_table.c.scheduled_start.asc(), appointment_table.c.appointment_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_visit(row) for row in rows]

    def atomic(self) -> contextlib.AbstractContextManager[None]:
        # PostgreSQL serializes concurrent updates via SELECT ... FOR UPDATE row locks.
        return contextlib.nullcontext()

    def get_visit_by_id(self, appointment_id: uuid.UUID) -> TechnicianVisitItem | None:
        stmt = select(appointment_table).where(appointment_table.c.appointment_id == appointment_id)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_visit(row) if row is not None else None

    def lock_visit_by_id(self, appointment_id: uuid.UUID) -> TechnicianVisitItem | None:
        stmt = (
            select(appointment_table)
            .where(appointment_table.c.appointment_id == appointment_id)
            .with_for_update()
        )
        row = self._db.execute(stmt).mappings().first()
        return _row_to_visit(row) if row is not None else None

    def rollback(self) -> None:
        self._db.rollback()

    def record_visit_outcome(
        self,
        appointment_id: uuid.UUID,
        *,
        visit_status: VisitOutcomeStatus,
        actual_start: datetime | None,
        actual_end: datetime | None,
        outcome_notes: str | None,
    ) -> TechnicianVisitItem | None:
        try:
            lock_stmt = (
                select(appointment_table.c.appointment_id)
                .where(appointment_table.c.appointment_id == appointment_id)
                .with_for_update()
            )
            if self._db.execute(lock_stmt).scalar_one_or_none() is None:
                self._db.rollback()
                return None

            stmt = (
                update(appointment_table)
                .where(appointment_table.c.appointment_id == appointment_id)
                .values(
                    visit_status=visit_status.value,
                    actual_start=actual_start,
                    actual_end=actual_end,
                    outcome_notes=outcome_notes,
                )
                .returning(*appointment_table.c)
            )
            row = self._db.execute(stmt).mappings().first()
            if row is None:
                self._db.rollback()
                return None
            item = _row_to_visit(row)
            self._db.commit()
            return item
        except Exception:
            self._db.rollback()
            raise
