"""Repository protocols and adapters for technician job assignments (M5-04 / KAN-286).

Maps directly to the approved `technician_assignment` table in `app.models.domain`.
No schema or Alembic migration changes are required for M5-04.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Protocol

from sqlalchemy import RowMapping, and_, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.models.domain import technician_assignment as assignment_table
from app.models.service_job import JobStatus
from app.repositories.service_job import ServiceJobRepository
from app.schemas.service_job import JobStatusUpdate
from app.services.service_job import ServiceJobService


class AssignmentRole(StrEnum):
    """Role a technician holds on a service job."""

    PRIMARY = "PRIMARY"
    ASSISTANT = "ASSISTANT"


class AssignmentStatus(StrEnum):
    """Lifecycle status of a technician assignment row."""

    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True, slots=True)
class AssignmentRecord:
    """Domain record mirroring the `technician_assignment` table."""

    assignment_id: uuid.UUID
    job_id: uuid.UUID
    technician_id: uuid.UUID
    assigned_by_user_id: uuid.UUID
    assignment_role: AssignmentRole
    assignment_status: AssignmentStatus
    assigned_at: datetime
    unassigned_at: datetime | None


class JobWorkflowGateway(Protocol):
    """Boundary connecting M5-04 assignments with M4's `service_job` lifecycle."""

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        """Return the current status of a job, or None if not found."""

    def lock_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        """Lock the job row for the current transaction and return its status."""

    def mark_job_assigned(
        self,
        job_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        change_note: str | None = None,
    ) -> None:
        """Transition an APPROVED job to ASSIGNED via `ServiceJobService.change_status`."""

    def rollback(self) -> None:
        """Roll back the current transaction on failure."""

    def commit(self) -> None:
        """Commit the current transaction when no status transition was needed."""


class AssignmentRepository(Protocol):
    """Persistence contract for technician job assignments (M5-04)."""

    def get_by_id(self, assignment_id: uuid.UUID) -> AssignmentRecord | None:
        """Fetch an assignment row by UUID."""

    def list_for_job(
        self,
        job_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        """List assignments for a job ordered newest first."""

    def list_for_technician(
        self,
        technician_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        """List assignments for a technician ordered newest first."""

    def has_active_assignment(self, job_id: uuid.UUID, technician_id: uuid.UUID) -> bool:
        """Return True when a technician has an ACTIVE assignment on the job."""

    def create(
        self,
        *,
        job_id: uuid.UUID,
        technician_id: uuid.UUID,
        assigned_by_user_id: uuid.UUID,
        assignment_role: AssignmentRole = AssignmentRole.PRIMARY,
        assigned_at: datetime | None = None,
        commit: bool = True,
    ) -> AssignmentRecord:
        """Create an ACTIVE assignment enforcing uniqueness and single active PRIMARY rules."""

    def update(
        self,
        assignment_id: uuid.UUID,
        *,
        assignment_role: AssignmentRole | None = None,
        assignment_status: AssignmentStatus | None = None,
        unassigned_at: datetime | None = None,
        commit: bool = True,
    ) -> AssignmentRecord | None:
        """Update role and/or status on an existing assignment row."""

    def reassign(
        self,
        assignment_id: uuid.UUID,
        *,
        new_technician_id: uuid.UUID,
        assigned_by_user_id: uuid.UUID,
        assignment_role: AssignmentRole | None = None,
        at: datetime | None = None,
        commit: bool = True,
    ) -> tuple[AssignmentRecord, AssignmentRecord] | None:
        """Atomically cancel an ACTIVE assignment and create the replacement ACTIVE assignment."""


def _check_active_conflicts(
    active_rows: list[AssignmentRecord],
    *,
    technician_id: uuid.UUID,
    assignment_role: AssignmentRole,
    exclude_assignment_id: uuid.UUID | None = None,
) -> None:
    for row in active_rows:
        if exclude_assignment_id is not None and row.assignment_id == exclude_assignment_id:
            continue
        if row.technician_id == technician_id:
            raise ConflictError(
                "Technician is already actively assigned to this job.",
                code="DUPLICATE_ACTIVE_ASSIGNMENT",
            )
        if (
            assignment_role == AssignmentRole.PRIMARY
            and row.assignment_role == AssignmentRole.PRIMARY
        ):
            raise ConflictError(
                "This job already has an active primary technician.",
                code="PRIMARY_TECHNICIAN_ALREADY_ASSIGNED",
            )


class InMemoryJobWorkflowGateway:
    """Thread-safe in-memory JobWorkflowGateway for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._statuses: dict[uuid.UUID, JobStatus] = {}
        self.status_history: list[
            tuple[uuid.UUID, JobStatus, JobStatus, uuid.UUID, str | None]
        ] = []

    def seed_job(self, job_id: uuid.UUID, status: JobStatus) -> None:
        with self._lock:
            self._statuses[job_id] = status

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        with self._lock:
            return self._statuses.get(job_id)

    def lock_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        return self.get_job_status(job_id)

    def mark_job_assigned(
        self,
        job_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        change_note: str | None = None,
    ) -> None:
        with self._lock:
            previous = self._statuses.get(job_id)
            if previous is None:
                return
            self._statuses[job_id] = JobStatus.ASSIGNED
            self.status_history.append((job_id, previous, JobStatus.ASSIGNED, user_id, change_note))

    def rollback(self) -> None:
        return None

    def commit(self) -> None:
        return None


class SqlAlchemyJobWorkflowGateway:
    """PostgreSQL JobWorkflowGateway delegating transitions to `ServiceJobService`."""

    def __init__(self, db: Session) -> None:
        self._db = db
        self._jobs = ServiceJobRepository(db)
        self._service = ServiceJobService(db)

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        job = self._jobs.get(job_id)
        return JobStatus(job.current_status) if job is not None else None

    def lock_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        job = self._jobs.get_for_update(job_id)
        return JobStatus(job.current_status) if job is not None else None

    def mark_job_assigned(
        self,
        job_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        change_note: str | None = None,
    ) -> None:
        payload = JobStatusUpdate(new_status=JobStatus.ASSIGNED, change_note=change_note)
        # Reuses the current transaction/session so the assignment row and status change
        # plus job_status_history entry commit together atomically.
        self._service.change_status(job_id, payload, user_id, assigned_only=False)

    def rollback(self) -> None:
        self._db.rollback()

    def commit(self) -> None:
        self._db.commit()


class InMemoryAssignmentRepository:
    """Thread-safe in-memory AssignmentRepository for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[uuid.UUID, AssignmentRecord] = {}

    def get_by_id(self, assignment_id: uuid.UUID) -> AssignmentRecord | None:
        with self._lock:
            return self._records.get(assignment_id)

    def list_for_job(
        self,
        job_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        with self._lock:
            items = [r for r in self._records.values() if r.job_id == job_id]
        if assignment_status is not None:
            items = [r for r in items if r.assignment_status == assignment_status]
        items.sort(key=lambda r: (r.assigned_at, str(r.assignment_id)), reverse=True)
        return items

    def list_for_technician(
        self,
        technician_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        with self._lock:
            items = [r for r in self._records.values() if r.technician_id == technician_id]
        if assignment_status is not None:
            items = [r for r in items if r.assignment_status == assignment_status]
        items.sort(key=lambda r: (r.assigned_at, str(r.assignment_id)), reverse=True)
        return items

    def has_active_assignment(self, job_id: uuid.UUID, technician_id: uuid.UUID) -> bool:
        with self._lock:
            return any(
                r.job_id == job_id
                and r.technician_id == technician_id
                and r.assignment_status == AssignmentStatus.ACTIVE
                for r in self._records.values()
            )

    def create(
        self,
        *,
        job_id: uuid.UUID,
        technician_id: uuid.UUID,
        assigned_by_user_id: uuid.UUID,
        assignment_role: AssignmentRole = AssignmentRole.PRIMARY,
        assigned_at: datetime | None = None,
        commit: bool = True,
    ) -> AssignmentRecord:
        ts = assigned_at or datetime.now(UTC)
        with self._lock:
            active_for_job = [
                r
                for r in self._records.values()
                if r.job_id == job_id and r.assignment_status == AssignmentStatus.ACTIVE
            ]
            _check_active_conflicts(
                active_for_job,
                technician_id=technician_id,
                assignment_role=assignment_role,
            )
            record = AssignmentRecord(
                assignment_id=uuid.uuid4(),
                job_id=job_id,
                technician_id=technician_id,
                assigned_by_user_id=assigned_by_user_id,
                assignment_role=assignment_role,
                assignment_status=AssignmentStatus.ACTIVE,
                assigned_at=ts,
                unassigned_at=None,
            )
            self._records[record.assignment_id] = record
            return record

    def update(
        self,
        assignment_id: uuid.UUID,
        *,
        assignment_role: AssignmentRole | None = None,
        assignment_status: AssignmentStatus | None = None,
        unassigned_at: datetime | None = None,
        commit: bool = True,
    ) -> AssignmentRecord | None:
        with self._lock:
            existing = self._records.get(assignment_id)
            if existing is None:
                return None
            new_role = assignment_role if assignment_role is not None else existing.assignment_role
            new_status = (
                assignment_status if assignment_status is not None else existing.assignment_status
            )
            if new_status == AssignmentStatus.ACTIVE and new_role == AssignmentRole.PRIMARY:
                active_for_job = [
                    r
                    for r in self._records.values()
                    if r.job_id == existing.job_id
                    and r.assignment_status == AssignmentStatus.ACTIVE
                ]
                _check_active_conflicts(
                    active_for_job,
                    technician_id=uuid.uuid4(),  # Skip self duplicate check; only PRIMARY check.
                    assignment_role=new_role,
                    exclude_assignment_id=assignment_id,
                )
            updated = replace(
                existing,
                assignment_role=new_role,
                assignment_status=new_status,
                unassigned_at=(
                    unassigned_at if unassigned_at is not None else existing.unassigned_at
                ),
            )
            self._records[assignment_id] = updated
            return updated

    def reassign(
        self,
        assignment_id: uuid.UUID,
        *,
        new_technician_id: uuid.UUID,
        assigned_by_user_id: uuid.UUID,
        assignment_role: AssignmentRole | None = None,
        at: datetime | None = None,
        commit: bool = True,
    ) -> tuple[AssignmentRecord, AssignmentRecord] | None:
        ts = at or datetime.now(UTC)
        with self._lock:
            existing = self._records.get(assignment_id)
            if existing is None:
                return None
            target_role = (
                assignment_role if assignment_role is not None else existing.assignment_role
            )
            active_for_job = [
                r
                for r in self._records.values()
                if r.job_id == existing.job_id and r.assignment_status == AssignmentStatus.ACTIVE
            ]
            _check_active_conflicts(
                active_for_job,
                technician_id=new_technician_id,
                assignment_role=target_role,
                exclude_assignment_id=assignment_id,
            )
            closed_ts = max(ts, existing.assigned_at)
            cancelled = replace(
                existing,
                assignment_status=AssignmentStatus.CANCELLED,
                unassigned_at=closed_ts,
            )
            replacement = AssignmentRecord(
                assignment_id=uuid.uuid4(),
                job_id=existing.job_id,
                technician_id=new_technician_id,
                assigned_by_user_id=assigned_by_user_id,
                assignment_role=target_role,
                assignment_status=AssignmentStatus.ACTIVE,
                assigned_at=closed_ts,
                unassigned_at=None,
            )
            self._records[assignment_id] = cancelled
            self._records[replacement.assignment_id] = replacement
            return cancelled, replacement


def _row_to_record(row: RowMapping) -> AssignmentRecord:
    return AssignmentRecord(
        assignment_id=row["assignment_id"],
        job_id=row["job_id"],
        technician_id=row["technician_id"],
        assigned_by_user_id=row["assigned_by_user_id"],
        assignment_role=AssignmentRole(row["assignment_role"]),
        assignment_status=AssignmentStatus(row["assignment_status"]),
        assigned_at=row["assigned_at"],
        unassigned_at=row["unassigned_at"],
    )


class SqlAlchemyAssignmentRepository:
    """PostgreSQL SQLAlchemy repository bound to approved `technician_assignment` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, assignment_id: uuid.UUID) -> AssignmentRecord | None:
        stmt = select(assignment_table).where(assignment_table.c.assignment_id == assignment_id)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def _list_active_for_job_in_tx(self, job_id: uuid.UUID) -> list[AssignmentRecord]:
        stmt = select(assignment_table).where(
            and_(
                assignment_table.c.job_id == job_id,
                assignment_table.c.assignment_status == AssignmentStatus.ACTIVE.value,
            )
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def list_for_job(
        self,
        job_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        filters = [assignment_table.c.job_id == job_id]
        if assignment_status is not None:
            filters.append(assignment_table.c.assignment_status == assignment_status.value)
        stmt = (
            select(assignment_table)
            .where(and_(*filters))
            .order_by(assignment_table.c.assigned_at.desc(), assignment_table.c.assignment_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def list_for_technician(
        self,
        technician_id: uuid.UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        filters = [assignment_table.c.technician_id == technician_id]
        if assignment_status is not None:
            filters.append(assignment_table.c.assignment_status == assignment_status.value)
        stmt = (
            select(assignment_table)
            .where(and_(*filters))
            .order_by(assignment_table.c.assigned_at.desc(), assignment_table.c.assignment_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def has_active_assignment(self, job_id: uuid.UUID, technician_id: uuid.UUID) -> bool:
        stmt = (
            select(assignment_table.c.assignment_id)
            .where(
                and_(
                    assignment_table.c.job_id == job_id,
                    assignment_table.c.technician_id == technician_id,
                    assignment_table.c.assignment_status == AssignmentStatus.ACTIVE.value,
                )
            )
            .limit(1)
        )
        return self._db.execute(stmt).scalar_one_or_none() is not None

    def create(
        self,
        *,
        job_id: uuid.UUID,
        technician_id: uuid.UUID,
        assigned_by_user_id: uuid.UUID,
        assignment_role: AssignmentRole = AssignmentRole.PRIMARY,
        assigned_at: datetime | None = None,
        commit: bool = True,
    ) -> AssignmentRecord:
        ts = assigned_at or datetime.now(UTC)
        try:
            active_for_job = self._list_active_for_job_in_tx(job_id)
            _check_active_conflicts(
                active_for_job,
                technician_id=technician_id,
                assignment_role=assignment_role,
            )
            stmt = (
                insert(assignment_table)
                .values(
                    job_id=job_id,
                    technician_id=technician_id,
                    assigned_by_user_id=assigned_by_user_id,
                    assignment_role=assignment_role.value,
                    assignment_status=AssignmentStatus.ACTIVE.value,
                    assigned_at=ts,
                    unassigned_at=None,
                )
                .returning(*assignment_table.c)
            )
            row = self._db.execute(stmt).mappings().one()
            record = _row_to_record(row)
            if commit:
                self._db.commit()
            return record
        except IntegrityError as exc:
            self._db.rollback()
            raise ConflictError(
                "Technician is already actively assigned to this job.",
                code="DUPLICATE_ACTIVE_ASSIGNMENT",
            ) from exc
        except Exception:
            self._db.rollback()
            raise

    def update(
        self,
        assignment_id: uuid.UUID,
        *,
        assignment_role: AssignmentRole | None = None,
        assignment_status: AssignmentStatus | None = None,
        unassigned_at: datetime | None = None,
        commit: bool = True,
    ) -> AssignmentRecord | None:
        try:
            existing = self.get_by_id(assignment_id)
            if existing is None:
                if commit:
                    self._db.rollback()
                return None

            new_role = assignment_role if assignment_role is not None else existing.assignment_role
            new_status = (
                assignment_status if assignment_status is not None else existing.assignment_status
            )
            if new_status == AssignmentStatus.ACTIVE and new_role == AssignmentRole.PRIMARY:
                active_for_job = self._list_active_for_job_in_tx(existing.job_id)
                _check_active_conflicts(
                    active_for_job,
                    technician_id=uuid.uuid4(),
                    assignment_role=new_role,
                    exclude_assignment_id=assignment_id,
                )

            values: dict[str, object] = {
                "assignment_role": new_role.value,
                "assignment_status": new_status.value,
            }
            if unassigned_at is not None:
                values["unassigned_at"] = max(unassigned_at, existing.assigned_at)

            stmt = (
                update(assignment_table)
                .where(assignment_table.c.assignment_id == assignment_id)
                .values(**values)
                .returning(*assignment_table.c)
            )
            row = self._db.execute(stmt).mappings().first()
            if row is None:
                self._db.rollback()
                return None
            record = _row_to_record(row)
            if commit:
                self._db.commit()
            return record
        except Exception:
            self._db.rollback()
            raise

    def reassign(
        self,
        assignment_id: uuid.UUID,
        *,
        new_technician_id: uuid.UUID,
        assigned_by_user_id: uuid.UUID,
        assignment_role: AssignmentRole | None = None,
        at: datetime | None = None,
        commit: bool = True,
    ) -> tuple[AssignmentRecord, AssignmentRecord] | None:
        ts = at or datetime.now(UTC)
        try:
            existing = self.get_by_id(assignment_id)
            if existing is None:
                if commit:
                    self._db.rollback()
                return None

            target_role = (
                assignment_role if assignment_role is not None else existing.assignment_role
            )
            active_for_job = self._list_active_for_job_in_tx(existing.job_id)
            _check_active_conflicts(
                active_for_job,
                technician_id=new_technician_id,
                assignment_role=target_role,
                exclude_assignment_id=assignment_id,
            )

            closed_ts = max(ts, existing.assigned_at)
            cancel_stmt = (
                update(assignment_table)
                .where(assignment_table.c.assignment_id == assignment_id)
                .values(
                    assignment_status=AssignmentStatus.CANCELLED.value,
                    unassigned_at=closed_ts,
                )
                .returning(*assignment_table.c)
            )
            cancelled_row = self._db.execute(cancel_stmt).mappings().one()
            insert_stmt = (
                insert(assignment_table)
                .values(
                    job_id=existing.job_id,
                    technician_id=new_technician_id,
                    assigned_by_user_id=assigned_by_user_id,
                    assignment_role=target_role.value,
                    assignment_status=AssignmentStatus.ACTIVE.value,
                    assigned_at=closed_ts,
                    unassigned_at=None,
                )
                .returning(*assignment_table.c)
            )
            new_row = self._db.execute(insert_stmt).mappings().one()
            if commit:
                self._db.commit()
            return _row_to_record(cancelled_row), _row_to_record(new_row)
        except IntegrityError as exc:
            self._db.rollback()
            raise ConflictError(
                "Technician is already actively assigned to this job.",
                code="DUPLICATE_ACTIVE_ASSIGNMENT",
            ) from exc
        except Exception:
            self._db.rollback()
            raise
