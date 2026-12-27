"""Repository protocols and adapters for technician availability persistence (M5-03).

Maps directly to the approved `technician_availability` table in `app.models.domain`.
No schema or Alembic migration changes are required for M5-03.

Day-of-week convention: `0 = Monday ... 6 = Sunday` (matches Python `date.weekday()`).
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from datetime import date, time
from typing import Protocol

from sqlalchemy import RowMapping, and_, delete, insert, select, update
from sqlalchemy.orm import Session

from app.models.domain import technician_availability as availability_table


@dataclass(frozen=True, slots=True)
class AvailabilityRecord:
    """Domain record mirroring the `technician_availability` table."""

    availability_id: uuid.UUID
    technician_id: uuid.UUID
    day_of_week: int
    start_time: time
    end_time: time
    effective_from: date
    effective_to: date | None


def date_ranges_overlap(
    start_a: date,
    end_a: date | None,
    start_b: date,
    end_b: date | None,
) -> bool:
    """Return True when two inclusive effective-date ranges overlap (None = open-ended)."""
    eff_end_a = end_a if end_a is not None else date.max
    eff_end_b = end_b if end_b is not None else date.max
    return start_a <= eff_end_b and start_b <= eff_end_a


def time_ranges_overlap(
    start_a: time,
    end_a: time,
    start_b: time,
    end_b: time,
) -> bool:
    """Return True when two half-open [start, end) time ranges overlap."""
    return start_a < end_b and start_b < end_a


def availability_windows_overlap(
    *,
    day_a: int,
    start_a: time,
    end_a: time,
    eff_from_a: date,
    eff_to_a: date | None,
    day_b: int,
    start_b: time,
    end_b: time,
    eff_from_b: date,
    eff_to_b: date | None,
) -> bool:
    """Return True when two availability windows conflict on day, effective date, and time."""
    if day_a != day_b:
        return False
    if not date_ranges_overlap(eff_from_a, eff_to_a, eff_from_b, eff_to_b):
        return False
    return time_ranges_overlap(start_a, end_a, start_b, end_b)


class AvailabilityRepository(Protocol):
    """Persistence contract for technician availability windows (M5-03)."""

    def get_by_id(self, availability_id: uuid.UUID) -> AvailabilityRecord | None:
        """Fetch an availability record by UUID."""

    def list_for_technician(
        self,
        technician_id: uuid.UUID,
        *,
        day_of_week: int | None = None,
        active_on: date | None = None,
    ) -> list[AvailabilityRecord]:
        """Return availability windows for a technician with optional day/date filters."""

    def create(
        self,
        *,
        technician_id: uuid.UUID,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None = None,
    ) -> AvailabilityRecord:
        """Persist a new availability window."""

    def update(
        self,
        availability_id: uuid.UUID,
        *,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None,
    ) -> AvailabilityRecord | None:
        """Persist updated values for an existing availability window."""

    def delete(self, availability_id: uuid.UUID) -> bool:
        """Delete an availability window. Returns True if deleted."""


def _is_active_on(record: AvailabilityRecord, target: date) -> bool:
    if target < record.effective_from:
        return False
    if record.effective_to is not None and target > record.effective_to:
        return False
    return True


class InMemoryAvailabilityRepository:
    """Thread-safe in-memory AvailabilityRepository for isolated unit and API testing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._records: dict[uuid.UUID, AvailabilityRecord] = {}

    def get_by_id(self, availability_id: uuid.UUID) -> AvailabilityRecord | None:
        with self._lock:
            return self._records.get(availability_id)

    def list_for_technician(
        self,
        technician_id: uuid.UUID,
        *,
        day_of_week: int | None = None,
        active_on: date | None = None,
    ) -> list[AvailabilityRecord]:
        with self._lock:
            items = [r for r in self._records.values() if r.technician_id == technician_id]
        if day_of_week is not None:
            items = [r for r in items if r.day_of_week == day_of_week]
        if active_on is not None:
            items = [r for r in items if _is_active_on(r, active_on)]
        items.sort(key=lambda r: (r.day_of_week, r.effective_from, r.start_time))
        return items

    def create(
        self,
        *,
        technician_id: uuid.UUID,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None = None,
    ) -> AvailabilityRecord:
        record = AvailabilityRecord(
            availability_id=uuid.uuid4(),
            technician_id=technician_id,
            day_of_week=day_of_week,
            start_time=start_time,
            end_time=end_time,
            effective_from=effective_from,
            effective_to=effective_to,
        )
        with self._lock:
            self._records[record.availability_id] = record
        return record

    def update(
        self,
        availability_id: uuid.UUID,
        *,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None,
    ) -> AvailabilityRecord | None:
        with self._lock:
            existing = self._records.get(availability_id)
            if existing is None:
                return None
            updated = replace(
                existing,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                effective_from=effective_from,
                effective_to=effective_to,
            )
            self._records[availability_id] = updated
            return updated

    def delete(self, availability_id: uuid.UUID) -> bool:
        with self._lock:
            return self._records.pop(availability_id, None) is not None


def _row_to_record(row: RowMapping) -> AvailabilityRecord:
    return AvailabilityRecord(
        availability_id=row["availability_id"],
        technician_id=row["technician_id"],
        day_of_week=int(row["day_of_week"]),
        start_time=row["start_time"],
        end_time=row["end_time"],
        effective_from=row["effective_from"],
        effective_to=row["effective_to"],
    )


class SqlAlchemyAvailabilityRepository:
    """PostgreSQL SQLAlchemy repository bound to approved `technician_availability` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, availability_id: uuid.UUID) -> AvailabilityRecord | None:
        stmt = select(availability_table).where(
            availability_table.c.availability_id == availability_id
        )
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def list_for_technician(
        self,
        technician_id: uuid.UUID,
        *,
        day_of_week: int | None = None,
        active_on: date | None = None,
    ) -> list[AvailabilityRecord]:
        filters = [availability_table.c.technician_id == technician_id]
        if day_of_week is not None:
            filters.append(availability_table.c.day_of_week == day_of_week)
        if active_on is not None:
            filters.append(availability_table.c.effective_from <= active_on)
            filters.append(
                (availability_table.c.effective_to.is_(None))
                | (availability_table.c.effective_to >= active_on)
            )
        stmt = (
            select(availability_table)
            .where(and_(*filters))
            .order_by(
                availability_table.c.day_of_week.asc(),
                availability_table.c.effective_from.asc(),
                availability_table.c.start_time.asc(),
            )
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def create(
        self,
        *,
        technician_id: uuid.UUID,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None = None,
    ) -> AvailabilityRecord:
        stmt = (
            insert(availability_table)
            .values(
                technician_id=technician_id,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                effective_from=effective_from,
                effective_to=effective_to,
            )
            .returning(availability_table.c.availability_id)
        )
        availability_id = self._db.execute(stmt).scalar_one()
        self._db.commit()
        record = self.get_by_id(availability_id)
        assert record is not None
        return record

    def update(
        self,
        availability_id: uuid.UUID,
        *,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None,
    ) -> AvailabilityRecord | None:
        stmt = (
            update(availability_table)
            .where(availability_table.c.availability_id == availability_id)
            .values(
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                effective_from=effective_from,
                effective_to=effective_to,
            )
            .returning(availability_table.c.availability_id)
        )
        updated_id = self._db.execute(stmt).scalar_one_or_none()
        if updated_id is None:
            self._db.rollback()
            return None
        self._db.commit()
        return self.get_by_id(updated_id)

    def delete(self, availability_id: uuid.UUID) -> bool:
        stmt = delete(availability_table).where(
            availability_table.c.availability_id == availability_id
        )
        result = self._db.execute(stmt)
        self._db.commit()
        return bool(result.rowcount)
