"""Repository protocols and adapters for warranty persistence (M5-08 / KAN-324).

Maps directly to the approved `warranty` table in `app.models.domain`.
No schema or Alembic migration changes are required for M5-08.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Protocol

from sqlalchemy import RowMapping, and_, insert, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError
from app.models.domain import device as device_table
from app.models.domain import service_job as service_job_table
from app.models.domain import warranty as warranty_table
from app.models.service_job import JobStatus


class WarrantyType(StrEnum):
    """Approved warranty types matching the `warranty` CHECK constraint."""

    DEVICE = "DEVICE"
    REPAIR = "REPAIR"
    SERVICE = "SERVICE"


class WarrantyStatus(StrEnum):
    """Approved warranty statuses matching the `warranty` CHECK constraint."""

    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    VOID = "VOID"
    CLAIMED = "CLAIMED"


@dataclass(frozen=True, slots=True)
class WarrantyRecord:
    """Domain record mirroring the `warranty` table."""

    warranty_id: uuid.UUID
    device_id: uuid.UUID | None
    service_job_id: uuid.UUID | None
    warranty_type: WarrantyType
    warranty_start: date
    warranty_end: date
    terms: str | None
    warranty_status: WarrantyStatus
    created_at: datetime


class WarrantyTargetGateway(Protocol):
    """Read-only boundary verifying linked device and service_job targets for M5-08."""

    def device_exists(self, device_id: uuid.UUID) -> bool:
        """Return True when the device exists."""

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        """Return the service job status, or None if not found."""


class InMemoryWarrantyTargetGateway:
    """Thread-safe in-memory WarrantyTargetGateway for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._devices: set[uuid.UUID] = set()
        self._jobs: dict[uuid.UUID, JobStatus] = {}

    def seed_device(self, device_id: uuid.UUID) -> None:
        with self._lock:
            self._devices.add(device_id)

    def seed_job(self, job_id: uuid.UUID, status: JobStatus) -> None:
        with self._lock:
            self._jobs[job_id] = status

    def device_exists(self, device_id: uuid.UUID) -> bool:
        with self._lock:
            return device_id in self._devices

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        with self._lock:
            return self._jobs.get(job_id)


class SqlAlchemyWarrantyTargetGateway:
    """PostgreSQL target checks bound to `device` and `service_job`."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def device_exists(self, device_id: uuid.UUID) -> bool:
        stmt = select(device_table.c.device_id).where(device_table.c.device_id == device_id)
        return self._db.execute(stmt).scalar_one_or_none() is not None

    def get_job_status(self, job_id: uuid.UUID) -> JobStatus | None:
        stmt = select(service_job_table.c.current_status).where(
            service_job_table.c.job_id == job_id
        )
        status = self._db.execute(stmt).scalar_one_or_none()
        return JobStatus(status) if status is not None else None


class WarrantyRepository(Protocol):
    """Persistence contract for device and service-job warranties (M5-08)."""

    def get_by_id(self, warranty_id: uuid.UUID) -> WarrantyRecord | None:
        """Fetch a warranty record by UUID."""

    def list_warranties(
        self,
        *,
        device_id: uuid.UUID | None = None,
        service_job_id: uuid.UUID | None = None,
        warranty_type: WarrantyType | None = None,
        warranty_status: WarrantyStatus | None = None,
        active_on: date | None = None,
    ) -> list[WarrantyRecord]:
        """List warranties matching optional filters newest first."""

    def create(
        self,
        *,
        device_id: uuid.UUID | None,
        service_job_id: uuid.UUID | None,
        warranty_type: WarrantyType,
        warranty_start: date,
        warranty_end: date,
        terms: str | None,
        warranty_status: WarrantyStatus = WarrantyStatus.ACTIVE,
    ) -> WarrantyRecord:
        """Persist a new warranty record."""

    def update(
        self,
        warranty_id: uuid.UUID,
        *,
        warranty_start: date,
        warranty_end: date,
        terms: str | None,
        warranty_status: WarrantyStatus,
        expected_status: WarrantyStatus | None = None,
    ) -> WarrantyRecord | None:
        """Update warranty dates, terms, and/or status atomically."""


class InMemoryWarrantyRepository:
    """Thread-safe in-memory WarrantyRepository for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[uuid.UUID, WarrantyRecord] = {}

    def get_by_id(self, warranty_id: uuid.UUID) -> WarrantyRecord | None:
        with self._lock:
            return self._records.get(warranty_id)

    def list_warranties(
        self,
        *,
        device_id: uuid.UUID | None = None,
        service_job_id: uuid.UUID | None = None,
        warranty_type: WarrantyType | None = None,
        warranty_status: WarrantyStatus | None = None,
        active_on: date | None = None,
    ) -> list[WarrantyRecord]:
        with self._lock:
            items = list(self._records.values())
        if device_id is not None:
            items = [r for r in items if r.device_id == device_id]
        if service_job_id is not None:
            items = [r for r in items if r.service_job_id == service_job_id]
        if warranty_type is not None:
            items = [r for r in items if r.warranty_type == warranty_type]
        if warranty_status is not None:
            items = [r for r in items if r.warranty_status == warranty_status]
        if active_on is not None:
            items = [
                r
                for r in items
                if r.warranty_status == WarrantyStatus.ACTIVE
                and r.warranty_start <= active_on <= r.warranty_end
            ]
        items.sort(key=lambda r: (r.created_at, str(r.warranty_id)), reverse=True)
        return items

    def create(
        self,
        *,
        device_id: uuid.UUID | None,
        service_job_id: uuid.UUID | None,
        warranty_type: WarrantyType,
        warranty_start: date,
        warranty_end: date,
        terms: str | None,
        warranty_status: WarrantyStatus = WarrantyStatus.ACTIVE,
    ) -> WarrantyRecord:
        record = WarrantyRecord(
            warranty_id=uuid.uuid4(),
            device_id=device_id,
            service_job_id=service_job_id,
            warranty_type=warranty_type,
            warranty_start=warranty_start,
            warranty_end=warranty_end,
            terms=terms,
            warranty_status=warranty_status,
            created_at=datetime.now(UTC),
        )
        with self._lock:
            self._records[record.warranty_id] = record
        return record

    def update(
        self,
        warranty_id: uuid.UUID,
        *,
        warranty_start: date,
        warranty_end: date,
        terms: str | None,
        warranty_status: WarrantyStatus,
        expected_status: WarrantyStatus | None = None,
    ) -> WarrantyRecord | None:
        with self._lock:
            existing = self._records.get(warranty_id)
            if existing is None:
                return None
            if expected_status is not None and existing.warranty_status != expected_status:
                raise BusinessRuleError(
                    f"A warranty in status {existing.warranty_status} cannot be modified.",
                    code="INVALID_WARRANTY_STATUS",
                )
            updated = replace(
                existing,
                warranty_start=warranty_start,
                warranty_end=warranty_end,
                terms=terms,
                warranty_status=warranty_status,
            )
            self._records[warranty_id] = updated
            return updated


def _row_to_record(row: RowMapping) -> WarrantyRecord:
    return WarrantyRecord(
        warranty_id=row["warranty_id"],
        device_id=row["device_id"],
        service_job_id=row["service_job_id"],
        warranty_type=WarrantyType(row["warranty_type"]),
        warranty_start=row["warranty_start"],
        warranty_end=row["warranty_end"],
        terms=row["terms"],
        warranty_status=WarrantyStatus(row["warranty_status"]),
        created_at=row["created_at"],
    )


class SqlAlchemyWarrantyRepository:
    """PostgreSQL SQLAlchemy repository bound to approved `warranty` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, warranty_id: uuid.UUID) -> WarrantyRecord | None:
        stmt = select(warranty_table).where(warranty_table.c.warranty_id == warranty_id)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def list_warranties(
        self,
        *,
        device_id: uuid.UUID | None = None,
        service_job_id: uuid.UUID | None = None,
        warranty_type: WarrantyType | None = None,
        warranty_status: WarrantyStatus | None = None,
        active_on: date | None = None,
    ) -> list[WarrantyRecord]:
        filters = []
        if device_id is not None:
            filters.append(warranty_table.c.device_id == device_id)
        if service_job_id is not None:
            filters.append(warranty_table.c.service_job_id == service_job_id)
        if warranty_type is not None:
            filters.append(warranty_table.c.warranty_type == warranty_type.value)
        if warranty_status is not None:
            filters.append(warranty_table.c.warranty_status == warranty_status.value)
        if active_on is not None:
            filters.append(warranty_table.c.warranty_status == WarrantyStatus.ACTIVE.value)
            filters.append(warranty_table.c.warranty_start <= active_on)
            filters.append(warranty_table.c.warranty_end >= active_on)
        stmt = (
            select(warranty_table)
            .where(and_(*filters) if filters else True)
            .order_by(warranty_table.c.created_at.desc(), warranty_table.c.warranty_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def create(
        self,
        *,
        device_id: uuid.UUID | None,
        service_job_id: uuid.UUID | None,
        warranty_type: WarrantyType,
        warranty_start: date,
        warranty_end: date,
        terms: str | None,
        warranty_status: WarrantyStatus = WarrantyStatus.ACTIVE,
    ) -> WarrantyRecord:
        try:
            stmt = (
                insert(warranty_table)
                .values(
                    device_id=device_id,
                    service_job_id=service_job_id,
                    warranty_type=warranty_type.value,
                    warranty_start=warranty_start,
                    warranty_end=warranty_end,
                    terms=terms,
                    warranty_status=warranty_status.value,
                )
                .returning(*warranty_table.c)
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
        warranty_id: uuid.UUID,
        *,
        warranty_start: date,
        warranty_end: date,
        terms: str | None,
        warranty_status: WarrantyStatus,
        expected_status: WarrantyStatus | None = None,
    ) -> WarrantyRecord | None:
        try:
            lock_stmt = (
                select(warranty_table.c.warranty_status)
                .where(warranty_table.c.warranty_id == warranty_id)
                .with_for_update()
            )
            current_status = self._db.execute(lock_stmt).scalar_one_or_none()
            if current_status is None:
                self._db.rollback()
                return None
            if expected_status is not None and current_status != expected_status.value:
                self._db.rollback()
                raise BusinessRuleError(
                    f"A warranty in status {current_status} cannot be modified.",
                    code="INVALID_WARRANTY_STATUS",
                )

            stmt = (
                update(warranty_table)
                .where(warranty_table.c.warranty_id == warranty_id)
                .values(
                    warranty_start=warranty_start,
                    warranty_end=warranty_end,
                    terms=terms,
                    warranty_status=warranty_status.value,
                )
                .returning(*warranty_table.c)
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
