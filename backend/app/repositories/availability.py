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

from app.core.exceptions import ConflictError, NotFoundError
from app.models.domain import technician as technician_table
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
        """Atomically persist a non-overlapping availability window.

        Raises `ConflictError(code="OVERLAPPING_AVAILABILITY")` if the window
        overlaps an existing record for the same technician, day, and effective
        date range, or `NotFoundError(code="TECHNICIAN_NOT_FOUND")` if the
        technician no longer exists.
        """

    def update(
        self,
        availability_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None,
    ) -> AvailabilityRecord | None:
        """Atomically update an availability window if it does not overlap another.

        When `technician_id` is supplied, verifies ownership under the same
        serializing lock/transaction. Raises
        `ConflictError(code="OVERLAPPING_AVAILABILITY")` on overlap.
        """

    def delete(self, availability_id: uuid.UUID) -> bool:
        """Delete an availability window. Returns True if deleted."""


def _ensure_no_overlap_against(
    existing_records: list[AvailabilityRecord],
    *,
    day_of_week: int,
    start_time: time,
    end_time: time,
    effective_from: date,
    effective_to: date | None,
    exclude_availability_id: uuid.UUID | None = None,
) -> None:
    for item in existing_records:
        if exclude_availability_id is not None and item.availability_id == exclude_availability_id:
            continue
        if availability_windows_overlap(
            day_a=day_of_week,
            start_a=start_time,
            end_a=end_time,
            eff_from_a=effective_from,
            eff_to_a=effective_to,
            day_b=item.day_of_week,
            start_b=item.start_time,
            end_b=item.end_time,
            eff_from_b=item.effective_from,
            eff_to_b=item.effective_to,
        ):
            raise ConflictError(
                "Availability window overlaps an existing record for this technician.",
                code="OVERLAPPING_AVAILABILITY",
            )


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
            existing = [
                r
                for r in self._records.values()
                if r.technician_id == technician_id and r.day_of_week == day_of_week
            ]
            _ensure_no_overlap_against(
                existing,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                effective_from=effective_from,
                effective_to=effective_to,
            )
            self._records[record.availability_id] = record
        return record

    def update(
        self,
        availability_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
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
            if technician_id is not None and existing.technician_id != technician_id:
                return None
            siblings = [
                r
                for r in self._records.values()
                if r.technician_id == existing.technician_id and r.day_of_week == day_of_week
            ]
            _ensure_no_overlap_against(
                siblings,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                effective_from=effective_from,
                effective_to=effective_to,
                exclude_availability_id=availability_id,
            )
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

    def _lock_technician_row(self, technician_id: uuid.UUID) -> bool:
        """Acquire an exclusive row lock on the parent technician row within the transaction.

        In PostgreSQL, concurrent creates/updates for the same technician serialize on
        this `FOR UPDATE` lock while operations for different technicians proceed in
        parallel. Under `READ COMMITTED`, the subsequent availability `SELECT` sees all
        rows committed before the lock was acquired.
        """
        lock_stmt = (
            select(technician_table.c.technician_id)
            .where(technician_table.c.technician_id == technician_id)
            .with_for_update()
        )
        return self._db.execute(lock_stmt).scalar_one_or_none() is not None

    def _list_day_windows_in_tx(
        self,
        technician_id: uuid.UUID,
        day_of_week: int,
    ) -> list[AvailabilityRecord]:
        stmt = select(availability_table).where(
            and_(
                availability_table.c.technician_id == technician_id,
                availability_table.c.day_of_week == day_of_week,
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
        try:
            if not self._lock_technician_row(technician_id):
                raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
            existing = self._list_day_windows_in_tx(technician_id, day_of_week)
            _ensure_no_overlap_against(
                existing,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                effective_from=effective_from,
                effective_to=effective_to,
            )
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
                .returning(*availability_table.c)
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
        availability_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None,
    ) -> AvailabilityRecord | None:
        try:
            target_technician_id = technician_id
            if target_technician_id is None:
                owner_stmt = select(availability_table.c.technician_id).where(
                    availability_table.c.availability_id == availability_id
                )
                target_technician_id = self._db.execute(owner_stmt).scalar_one_or_none()
                if target_technician_id is None:
                    self._db.rollback()
                    return None

            if not self._lock_technician_row(target_technician_id):
                self._db.rollback()
                return None

            verify_owner_stmt = select(availability_table.c.technician_id).where(
                availability_table.c.availability_id == availability_id
            )
            owner_id = self._db.execute(verify_owner_stmt).scalar_one_or_none()
            if owner_id is None or owner_id != target_technician_id:
                self._db.rollback()
                return None

            siblings = self._list_day_windows_in_tx(target_technician_id, day_of_week)
            _ensure_no_overlap_against(
                siblings,
                day_of_week=day_of_week,
                start_time=start_time,
                end_time=end_time,
                effective_from=effective_from,
                effective_to=effective_to,
                exclude_availability_id=availability_id,
            )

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
                .returning(*availability_table.c)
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

    def delete(self, availability_id: uuid.UUID) -> bool:
        stmt = delete(availability_table).where(
            availability_table.c.availability_id == availability_id
        )
        result = self._db.execute(stmt)
        self._db.commit()
        return bool(result.rowcount)
