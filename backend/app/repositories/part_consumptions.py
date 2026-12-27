"""SQLAlchemy Core repository for M6-06 transactional parts consumption recording."""

import threading
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, and_, cast, desc, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.models.domain import (
    part,
    part_consumption,
    part_issue,
    part_issue_item,
    part_request,
    part_request_item,
    part_return_item,
    service_job,
    stock_movement,
    technician,
)
from app.models.security import AppUser
from app.schemas.stock import StockMovementType

_QTY_QUANTUM = Decimal("0.001")
ELIGIBLE_CONSUMPTION_JOB_STATUSES: frozenset[str] = frozenset(
    {"ASSIGNED", "IN_PROGRESS", "ON_HOLD"}
)
_SQLITE_LOCK_REGISTRY_GUARD = threading.Lock()
_SQLITE_CONSUMPTION_LOCKS: dict[str, threading.Lock] = {}


def _get_sqlite_lock(lock_key: str) -> threading.Lock:
    with _SQLITE_LOCK_REGISTRY_GUARD:
        lock = _SQLITE_CONSUMPTION_LOCKS.get(lock_key)
        if lock is None:
            lock = threading.Lock()
            _SQLITE_CONSUMPTION_LOCKS[lock_key] = lock
        return lock


@contextmanager
def _consumption_advisory_lock(db: Session, lock_key: str) -> Iterator[None]:
    """Serialize consumption writes via 64-bit PG advisory xact lock (or local lock on SQLite)."""
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else None
    if dialect_name == "postgresql":
        db.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, cast(0, BigInteger))))
        )
        yield
        return

    if dialect_name == "sqlite":
        lock = _get_sqlite_lock(lock_key)
        with lock:
            yield
        return

    yield


def _quantize_qty(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(_QTY_QUANTUM)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _extract_integrity_details(exc: IntegrityError) -> tuple[str | None, str]:
    constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
    error_message = str(exc.orig) if exc.orig is not None else ""
    return constraint_name, error_message


@dataclass(frozen=True, slots=True)
class TechnicianIdentityRecord:
    """Minimal projection of a staff user's linked technician profile."""

    technician_id: uuid.UUID
    user_id: uuid.UUID
    employee_code: str
    employment_status: str


@dataclass(frozen=True, slots=True)
class PartConsumptionRecord:
    """Read-only representation of a persisted part_consumption record."""

    consumption_id: uuid.UUID
    issue_item_id: uuid.UUID
    part_issue_id: uuid.UUID
    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    job_status: str
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    consumed_by_technician_id: uuid.UUID
    consumed_by_technician_employee_code: str
    consumed_by_technician_name: str
    recorded_by_user_id: uuid.UUID
    consumed_quantity: Decimal
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal
    movement_id: uuid.UUID | None
    consumed_at: datetime
    notes: str | None


@dataclass(frozen=True, slots=True)
class IssueItemOutstandingRecord:
    """Read-only outstanding accountability breakdown for one part_issue_item."""

    issue_item_id: uuid.UUID
    part_issue_id: uuid.UUID
    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    job_status: str
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    issued_to_technician_id: uuid.UUID
    issued_to_technician_employee_code: str
    issued_to_technician_name: str
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal
    consumption_count: int


class SqlAlchemyPartConsumptionRepository:
    """Transaction-safe SQLAlchemy repository for M6-06 parts consumption accountability."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _is_postgresql(self) -> bool:
        bind = self._db.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_technician_by_user_id(self, user_id: uuid.UUID) -> TechnicianIdentityRecord | None:
        """Resolve the technician profile linked to an authenticated staff user."""
        stmt = select(
            technician.c.technician_id,
            technician.c.user_id,
            technician.c.employee_code,
            technician.c.employment_status,
        ).where(technician.c.user_id == user_id)
        row = self._db.execute(stmt).mappings().one_or_none()
        if row is None:
            return None
        return TechnicianIdentityRecord(
            technician_id=row["technician_id"],
            user_id=row["user_id"],
            employee_code=row["employee_code"],
            employment_status=row["employment_status"],
        )

    def _totals_for_issue_items(
        self,
        issue_item_ids: Sequence[uuid.UUID],
    ) -> tuple[dict[uuid.UUID, Decimal], dict[uuid.UUID, Decimal], dict[uuid.UUID, Decimal]]:
        if not issue_item_ids:
            return {}, {}, {}

        consumed_rows = (
            self._db.execute(
                select(
                    part_consumption.c.issue_item_id,
                    func.coalesce(func.sum(part_consumption.c.consumed_quantity), 0).label("total"),
                )
                .where(part_consumption.c.issue_item_id.in_(issue_item_ids))
                .group_by(part_consumption.c.issue_item_id)
            )
            .mappings()
            .all()
        )
        returned_rows = (
            self._db.execute(
                select(
                    part_return_item.c.issue_item_id,
                    func.coalesce(func.sum(part_return_item.c.returned_quantity), 0).label("total"),
                )
                .where(part_return_item.c.issue_item_id.in_(issue_item_ids))
                .group_by(part_return_item.c.issue_item_id)
            )
            .mappings()
            .all()
        )
        adjusted_rows = (
            self._db.execute(
                select(
                    stock_movement.c.issue_item_id,
                    func.coalesce(func.sum(stock_movement.c.quantity), 0).label("total"),
                )
                .where(
                    and_(
                        stock_movement.c.issue_item_id.in_(issue_item_ids),
                        stock_movement.c.consumption_id.is_(None),
                        stock_movement.c.return_item_id.is_(None),
                        stock_movement.c.movement_type.in_(
                            [StockMovementType.ADJUSTMENT.value, StockMovementType.DAMAGE.value]
                        ),
                    )
                )
                .group_by(stock_movement.c.issue_item_id)
            )
            .mappings()
            .all()
        )
        consumed_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in consumed_rows}
        returned_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in returned_rows}
        adjusted_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in adjusted_rows}
        return consumed_map, returned_map, adjusted_map

    def _consumption_select(self) -> Any:
        return select(
            part_consumption.c.consumption_id,
            part_consumption.c.issue_item_id,
            part_issue.c.part_issue_id,
            part_issue.c.part_request_id,
            part_request.c.job_id,
            service_job.c.job_number,
            service_job.c.current_status.label("job_status"),
            part_request_item.c.part_id,
            part.c.sku,
            part.c.part_name,
            part.c.unit_of_measure,
            part_consumption.c.consumed_by_technician_id,
            technician.c.employee_code.label("consumed_by_technician_employee_code"),
            AppUser.full_name.label("consumed_by_technician_name"),
            part_consumption.c.recorded_by_user_id,
            part_consumption.c.consumed_quantity,
            part_issue_item.c.issued_quantity,
            stock_movement.c.movement_id,
            part_consumption.c.consumed_at,
            part_consumption.c.notes,
        ).select_from(
            part_consumption.join(
                part_issue_item,
                part_issue_item.c.issue_item_id == part_consumption.c.issue_item_id,
            )
            .join(part_issue, part_issue.c.part_issue_id == part_issue_item.c.part_issue_id)
            .join(
                part_request_item,
                part_request_item.c.request_item_id == part_issue_item.c.request_item_id,
            )
            .join(
                part_request,
                part_request.c.part_request_id == part_issue.c.part_request_id,
            )
            .join(service_job, service_job.c.job_id == part_request.c.job_id)
            .join(part, part.c.part_id == part_request_item.c.part_id)
            .join(
                technician,
                technician.c.technician_id == part_consumption.c.consumed_by_technician_id,
            )
            .join(AppUser, AppUser.user_id == technician.c.user_id)
            .outerjoin(
                stock_movement,
                and_(
                    stock_movement.c.consumption_id == part_consumption.c.consumption_id,
                    stock_movement.c.movement_type == StockMovementType.CONSUMPTION.value,
                ),
            )
        )

    def _to_consumption_record(
        self,
        row: Mapping[str, Any],
        *,
        total_consumed: Decimal,
        total_returned: Decimal,
        total_adjusted: Decimal = Decimal("0.000"),
    ) -> PartConsumptionRecord:
        consumed_at = _ensure_utc(row["consumed_at"])
        assert consumed_at is not None
        issued_qty = _quantize_qty(row["issued_quantity"])
        outstanding = max(
            Decimal("0.000"),
            _quantize_qty(issued_qty - total_consumed - total_returned - total_adjusted),
        )
        return PartConsumptionRecord(
            consumption_id=row["consumption_id"],
            issue_item_id=row["issue_item_id"],
            part_issue_id=row["part_issue_id"],
            part_request_id=row["part_request_id"],
            job_id=row["job_id"],
            job_number=row["job_number"],
            job_status=row["job_status"],
            part_id=row["part_id"],
            sku=row["sku"],
            part_name=row["part_name"],
            unit_of_measure=row["unit_of_measure"],
            consumed_by_technician_id=row["consumed_by_technician_id"],
            consumed_by_technician_employee_code=row["consumed_by_technician_employee_code"],
            consumed_by_technician_name=row["consumed_by_technician_name"],
            recorded_by_user_id=row["recorded_by_user_id"],
            consumed_quantity=_quantize_qty(row["consumed_quantity"]),
            issued_quantity=issued_qty,
            total_consumed_quantity=total_consumed,
            total_returned_quantity=total_returned,
            outstanding_quantity=outstanding,
            movement_id=row["movement_id"],
            consumed_at=consumed_at,
            notes=row["notes"],
        )

    def create(
        self,
        *,
        technician_user_id: uuid.UUID,
        issue_item_id: uuid.UUID,
        consumed_quantity: Decimal,
        expected_job_id: uuid.UUID | None = None,
        notes: str | None = None,
        reference_code: str | None = None,
        audit_callback: Callable[[PartConsumptionRecord], None] | None = None,
    ) -> PartConsumptionRecord:
        """Atomically record parts consumption against an issued item without double-deducting SHOP.

        Single common SHOP stock balance was already deducted during M6-05 issuing; this method
        enforces ``consumed_quantity <= issued - total_consumed - total_returned`` (BR-019),
        inserts ``part_consumption``, writes an append-only ``CONSUMPTION`` ``stock_movement``
        (BR-023), and writes ``audit_log`` in one transaction.
        """
        if (
            isinstance(consumed_quantity, bool)
            or not isinstance(consumed_quantity, Decimal)
            or not consumed_quantity.is_finite()
            or consumed_quantity <= Decimal("0")
        ):
            raise BusinessRuleError(
                "Consumed quantity must be a finite decimal greater than zero.",
                code="INVALID_CONSUMED_QUANTITY",
            )
        exponent = consumed_quantity.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -3:
            raise BusinessRuleError(
                "Consumed quantity supports at most 3 decimal places.",
                code="INVALID_CONSUMED_QUANTITY",
            )

        qty = _quantize_qty(consumed_quantity)
        is_pg = self._is_postgresql()
        lock_key = f"serviceflow:part_consumption:issue_item:{issue_item_id}"

        try:
            with _consumption_advisory_lock(self._db, lock_key):
                # 1. Lock & validate authenticated technician profile
                tech_stmt = (
                    select(
                        technician.c.technician_id,
                        technician.c.user_id,
                        technician.c.employee_code,
                        technician.c.employment_status,
                        AppUser.full_name.label("technician_full_name"),
                    )
                    .select_from(technician.join(AppUser, AppUser.user_id == technician.c.user_id))
                    .where(technician.c.user_id == technician_user_id)
                )
                if is_pg:
                    tech_stmt = tech_stmt.with_for_update(read=True, of=technician)
                tech_row = self._db.execute(tech_stmt).mappings().one_or_none()
                if tech_row is None:
                    raise ForbiddenError(
                        "An active technician profile is required to record parts consumption.",
                        code="TECHNICIAN_PROFILE_REQUIRED",
                    )
                if tech_row["employment_status"] != "ACTIVE":
                    raise ForbiddenError(
                        "Only active technicians can record parts consumption.",
                        code="TECHNICIAN_NOT_ACTIVE",
                    )
                technician_id: uuid.UUID = tech_row["technician_id"]

                # 2. Lock part_issue_item FOR UPDATE and load linked issue/request/job/part
                issue_item_stmt = (
                    select(
                        part_issue_item.c.issue_item_id,
                        part_issue_item.c.part_issue_id,
                        part_issue_item.c.request_item_id,
                        part_issue_item.c.issued_quantity,
                        part_issue.c.part_request_id,
                        part_issue.c.issued_to_technician_id,
                        part_issue.c.source_location_id,
                        part_request.c.job_id,
                        service_job.c.job_number,
                        service_job.c.current_status.label("job_status"),
                        part_request_item.c.part_id,
                        part.c.sku,
                        part.c.part_name,
                        part.c.unit_of_measure,
                    )
                    .select_from(
                        part_issue_item.join(
                            part_issue,
                            part_issue.c.part_issue_id == part_issue_item.c.part_issue_id,
                        )
                        .join(
                            part_request_item,
                            part_request_item.c.request_item_id
                            == part_issue_item.c.request_item_id,
                        )
                        .join(
                            part_request,
                            part_request.c.part_request_id == part_issue.c.part_request_id,
                        )
                        .join(service_job, service_job.c.job_id == part_request.c.job_id)
                        .join(part, part.c.part_id == part_request_item.c.part_id)
                    )
                    .where(part_issue_item.c.issue_item_id == issue_item_id)
                )
                if is_pg:
                    issue_item_stmt = issue_item_stmt.with_for_update(of=part_issue_item)
                line_row = self._db.execute(issue_item_stmt).mappings().one_or_none()
                if line_row is None:
                    raise NotFoundError(
                        "Issued part line item not found.",
                        code="ISSUE_ITEM_NOT_FOUND",
                    )

                # 3. Verify ownership BEFORE revealing job status or outstanding balance
                if line_row["issued_to_technician_id"] != technician_id:
                    raise ForbiddenError(
                        "You can only record consumption for parts issued to you.",
                        code="ISSUE_ITEM_NOT_OWNED_BY_TECHNICIAN",
                    )

                # 4. Validate optional expected_job_id cross-check & job eligibility
                if expected_job_id is not None and expected_job_id != line_row["job_id"]:
                    raise BusinessRuleError(
                        "The supplied job_id does not match the service job for this issue item.",
                        code="ISSUE_ITEM_JOB_MISMATCH",
                    )

                job_status: str = line_row["job_status"]
                if job_status not in ELIGIBLE_CONSUMPTION_JOB_STATUSES:
                    raise BusinessRuleError(
                        f"Service job in status '{job_status}' is not eligible for "
                        "parts consumption.",
                        code="JOB_NOT_ELIGIBLE_FOR_CONSUMPTION",
                    )

                # 5. Check optional reference_code idempotency under lock
                if reference_code is not None:
                    ref_prefix = f"[REF:{reference_code}]"
                    escaped_prefix = f"{_escape_like(ref_prefix.lower())}%"
                    dup_stmt = select(part_consumption.c.consumption_id).where(
                        and_(
                            part_consumption.c.issue_item_id == issue_item_id,
                            func.lower(part_consumption.c.notes).like(escaped_prefix, escape="\\"),
                        )
                    )
                    if self._db.execute(dup_stmt).first() is not None:
                        raise ConflictError(
                            f"A consumption record with reference code '{reference_code}' "
                            "has already been recorded for this issue item.",
                            code="DUPLICATE_PART_CONSUMPTION",
                        )

                # 6. Calculate outstanding qty (BR-019: issued - consumed - returned - adjusted)
                consumed_map, returned_map, adjusted_map = self._totals_for_issue_items(
                    [issue_item_id]
                )
                prev_consumed = consumed_map.get(issue_item_id, Decimal("0.000"))
                prev_returned = returned_map.get(issue_item_id, Decimal("0.000"))
                prev_adjusted = adjusted_map.get(issue_item_id, Decimal("0.000"))
                issued_qty = _quantize_qty(line_row["issued_quantity"])
                outstanding_before = _quantize_qty(
                    issued_qty - prev_consumed - prev_returned - prev_adjusted
                )

                if outstanding_before <= Decimal("0.000"):
                    raise ConflictError(
                        "No outstanding issued quantity remains to consume for this item.",
                        code="NO_OUTSTANDING_QUANTITY",
                    )
                if qty > outstanding_before:
                    raise BusinessRuleError(
                        "Consumed quantity exceeds outstanding issued quantity.",
                        code="CONSUMED_QUANTITY_EXCEEDS_OUTSTANDING",
                    )

                # 7. Insert part_consumption + CONSUMPTION stock_movement atomically
                now_utc = datetime.now(UTC)
                consumption_id = uuid.uuid4()
                stored_notes = notes
                if reference_code is not None:
                    prefix = f"[REF:{reference_code}]"
                    stored_notes = f"{prefix} {notes}" if notes else prefix

                self._db.execute(
                    insert(part_consumption).values(
                        consumption_id=consumption_id,
                        issue_item_id=issue_item_id,
                        consumed_by_technician_id=technician_id,
                        recorded_by_user_id=technician_user_id,
                        consumed_quantity=qty,
                        consumed_at=now_utc,
                        notes=stored_notes,
                    )
                )

                movement_id = uuid.uuid4()
                movement_note = (
                    f"Part consumption {consumption_id} for job {line_row['job_number']}"
                    if stored_notes is None
                    else f"Part consumption {consumption_id} for job {line_row['job_number']}: "
                    f"{stored_notes}"
                )
                self._db.execute(
                    insert(stock_movement).values(
                        movement_id=movement_id,
                        part_id=line_row["part_id"],
                        from_location_id=line_row["source_location_id"],
                        to_location_id=None,
                        related_job_id=line_row["job_id"],
                        issue_item_id=issue_item_id,
                        consumption_id=consumption_id,
                        return_item_id=None,
                        performed_by_user_id=technician_user_id,
                        movement_type=StockMovementType.CONSUMPTION.value,
                        quantity=qty,
                        reference_note=movement_note,
                        created_at=now_utc,
                    )
                )

                new_total_consumed = _quantize_qty(prev_consumed + qty)
                outstanding_after = _quantize_qty(
                    issued_qty - new_total_consumed - prev_returned - prev_adjusted
                )
                created_record = PartConsumptionRecord(
                    consumption_id=consumption_id,
                    issue_item_id=issue_item_id,
                    part_issue_id=line_row["part_issue_id"],
                    part_request_id=line_row["part_request_id"],
                    job_id=line_row["job_id"],
                    job_number=line_row["job_number"],
                    job_status=job_status,
                    part_id=line_row["part_id"],
                    sku=line_row["sku"],
                    part_name=line_row["part_name"],
                    unit_of_measure=line_row["unit_of_measure"],
                    consumed_by_technician_id=technician_id,
                    consumed_by_technician_employee_code=tech_row["employee_code"],
                    consumed_by_technician_name=tech_row["technician_full_name"],
                    recorded_by_user_id=technician_user_id,
                    consumed_quantity=qty,
                    issued_quantity=issued_qty,
                    total_consumed_quantity=new_total_consumed,
                    total_returned_quantity=prev_returned,
                    outstanding_quantity=outstanding_after,
                    movement_id=movement_id,
                    consumed_at=now_utc,
                    notes=stored_notes,
                )

                if audit_callback is not None:
                    audit_callback(created_record)

                self._db.commit()
                return created_record
        except IntegrityError as exc:
            self._db.rollback()
            constraint_name, error_message = _extract_integrity_details(exc)
            lowered = f"{constraint_name or ''} {error_message}".lower()
            if "consumed_quantity" in lowered:
                raise BusinessRuleError(
                    "Consumed quantity must be greater than zero.",
                    code="INVALID_CONSUMED_QUANTITY",
                ) from exc
            raise ConflictError(
                "Parts consumption could not be saved due to a data integrity constraint.",
                code="PART_CONSUMPTION_INTEGRITY_ERROR",
            ) from exc
        except Exception:
            self._db.rollback()
            raise

    def list_consumptions(
        self,
        *,
        technician_id: uuid.UUID | None = None,
        issue_item_id: uuid.UUID | None = None,
        part_issue_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartConsumptionRecord], int]:
        """Return paginated parts consumption records with optional role/entity filters."""
        conditions = []
        if technician_id is not None:
            conditions.append(part_consumption.c.consumed_by_technician_id == technician_id)
        if issue_item_id is not None:
            conditions.append(part_consumption.c.issue_item_id == issue_item_id)
        if part_issue_id is not None:
            conditions.append(part_issue.c.part_issue_id == part_issue_id)
        if job_id is not None:
            conditions.append(part_request.c.job_id == job_id)

        count_base = (
            part_consumption.join(
                part_issue_item,
                part_issue_item.c.issue_item_id == part_consumption.c.issue_item_id,
            )
            .join(part_issue, part_issue.c.part_issue_id == part_issue_item.c.part_issue_id)
            .join(part_request, part_request.c.part_request_id == part_issue.c.part_request_id)
        )
        total_stmt = select(func.count()).select_from(count_base)
        rows_stmt = self._consumption_select()
        if conditions:
            where_clause = and_(*conditions)
            total_stmt = total_stmt.where(where_clause)
            rows_stmt = rows_stmt.where(where_clause)

        total = int(self._db.execute(total_stmt).scalar_one())
        if total == 0:
            return [], 0

        offset = (page - 1) * page_size
        rows = (
            self._db.execute(
                rows_stmt.order_by(
                    desc(part_consumption.c.consumed_at),
                    desc(part_consumption.c.consumption_id),
                )
                .offset(offset)
                .limit(page_size)
            )
            .mappings()
            .all()
        )
        issue_item_ids = list({row["issue_item_id"] for row in rows})
        consumed_map, returned_map, adjusted_map = self._totals_for_issue_items(issue_item_ids)
        return [
            self._to_consumption_record(
                row,
                total_consumed=consumed_map.get(row["issue_item_id"], Decimal("0.000")),
                total_returned=returned_map.get(row["issue_item_id"], Decimal("0.000")),
                total_adjusted=adjusted_map.get(row["issue_item_id"], Decimal("0.000")),
            )
            for row in rows
        ], total

    def get_by_id(
        self,
        consumption_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
    ) -> PartConsumptionRecord | None:
        """Fetch a single consumption record, optionally scoped to one technician."""
        conditions = [part_consumption.c.consumption_id == consumption_id]
        if technician_id is not None:
            conditions.append(part_consumption.c.consumed_by_technician_id == technician_id)
        row = (
            self._db.execute(self._consumption_select().where(and_(*conditions)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        consumed_map, returned_map, adjusted_map = self._totals_for_issue_items(
            [row["issue_item_id"]]
        )
        return self._to_consumption_record(
            row,
            total_consumed=consumed_map.get(row["issue_item_id"], Decimal("0.000")),
            total_returned=returned_map.get(row["issue_item_id"], Decimal("0.000")),
            total_adjusted=adjusted_map.get(row["issue_item_id"], Decimal("0.000")),
        )

    def get_issue_item_outstanding(
        self,
        issue_item_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
    ) -> IssueItemOutstandingRecord | None:
        """Compute outstanding quantity for an issued line, optionally scoped to one technician."""
        conditions = [part_issue_item.c.issue_item_id == issue_item_id]
        if technician_id is not None:
            conditions.append(part_issue.c.issued_to_technician_id == technician_id)
        stmt = (
            select(
                part_issue_item.c.issue_item_id,
                part_issue_item.c.part_issue_id,
                part_issue.c.part_request_id,
                part_request.c.job_id,
                service_job.c.job_number,
                service_job.c.current_status.label("job_status"),
                part_request_item.c.part_id,
                part.c.sku,
                part.c.part_name,
                part.c.unit_of_measure,
                part_issue.c.issued_to_technician_id,
                technician.c.employee_code.label("issued_to_technician_employee_code"),
                AppUser.full_name.label("issued_to_technician_name"),
                part_issue_item.c.issued_quantity,
            )
            .select_from(
                part_issue_item.join(
                    part_issue, part_issue.c.part_issue_id == part_issue_item.c.part_issue_id
                )
                .join(
                    part_request_item,
                    part_request_item.c.request_item_id == part_issue_item.c.request_item_id,
                )
                .join(
                    part_request,
                    part_request.c.part_request_id == part_issue.c.part_request_id,
                )
                .join(service_job, service_job.c.job_id == part_request.c.job_id)
                .join(part, part.c.part_id == part_request_item.c.part_id)
                .join(
                    technician,
                    technician.c.technician_id == part_issue.c.issued_to_technician_id,
                )
                .join(AppUser, AppUser.user_id == technician.c.user_id)
            )
            .where(and_(*conditions))
        )
        row = self._db.execute(stmt).mappings().one_or_none()
        if row is None:
            return None

        consumed_map, returned_map, adjusted_map = self._totals_for_issue_items([issue_item_id])
        total_consumed = consumed_map.get(issue_item_id, Decimal("0.000"))
        total_returned = returned_map.get(issue_item_id, Decimal("0.000"))
        total_adjusted = adjusted_map.get(issue_item_id, Decimal("0.000"))
        issued_qty = _quantize_qty(row["issued_quantity"])
        outstanding = max(
            Decimal("0.000"),
            _quantize_qty(issued_qty - total_consumed - total_returned - total_adjusted),
        )
        consumption_count = int(
            self._db.execute(
                select(func.count())
                .select_from(part_consumption)
                .where(part_consumption.c.issue_item_id == issue_item_id)
            ).scalar_one()
        )
        return IssueItemOutstandingRecord(
            issue_item_id=row["issue_item_id"],
            part_issue_id=row["part_issue_id"],
            part_request_id=row["part_request_id"],
            job_id=row["job_id"],
            job_number=row["job_number"],
            job_status=row["job_status"],
            part_id=row["part_id"],
            sku=row["sku"],
            part_name=row["part_name"],
            unit_of_measure=row["unit_of_measure"],
            issued_to_technician_id=row["issued_to_technician_id"],
            issued_to_technician_employee_code=row["issued_to_technician_employee_code"],
            issued_to_technician_name=row["issued_to_technician_name"],
            issued_quantity=issued_qty,
            total_consumed_quantity=total_consumed,
            total_returned_quantity=total_returned,
            outstanding_quantity=outstanding,
            consumption_count=consumption_count,
        )
