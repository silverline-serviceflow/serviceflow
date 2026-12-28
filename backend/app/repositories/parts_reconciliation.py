"""SQLAlchemy Core repository for M6-08 outstanding custody, reconciliation, and closure gate."""

import re
import threading
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, and_, case, cast, desc, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.domain import (
    part,
    part_consumption,
    part_issue,
    part_issue_item,
    part_request,
    part_request_item,
    part_return,
    part_return_item,
    service_job,
    stock_movement,
    technician,
    technician_assignment,
)
from app.models.security import AppUser
from app.schemas.part_returns import PartReturnItemCondition
from app.schemas.parts_reconciliation import ReconciliationDiscrepancyType
from app.schemas.stock import StockMovementType

_QTY_QUANTUM = Decimal("0.001")
_RECON_TAG_PATTERN = re.compile(r"\[RECON:(LOST|DAMAGED_WRITE_OFF|OTHER_ADJUSTMENT)\]")
_SQLITE_LOCK_REGISTRY_GUARD = threading.Lock()
_SQLITE_RECON_LOCKS: dict[str, threading.Lock] = {}


def _get_sqlite_lock(lock_key: str) -> threading.Lock:
    with _SQLITE_LOCK_REGISTRY_GUARD:
        lock = _SQLITE_RECON_LOCKS.get(lock_key)
        if lock is None:
            lock = threading.Lock()
            _SQLITE_RECON_LOCKS[lock_key] = lock
        return lock


@contextmanager
def _reconciliation_advisory_lock(db: Session, lock_key: str) -> Iterator[None]:
    """Serialize reconciliation adjustments via 64-bit PG advisory xact lock (or SQLite lock)."""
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


def _parse_discrepancy_type(
    reference_note: str | None,
    movement_type: StockMovementType,
) -> ReconciliationDiscrepancyType:
    if reference_note:
        match = _RECON_TAG_PATTERN.search(reference_note)
        if match:
            return ReconciliationDiscrepancyType(match.group(1))
    if movement_type == StockMovementType.DAMAGE:
        return ReconciliationDiscrepancyType.DAMAGED_WRITE_OFF
    return ReconciliationDiscrepancyType.OTHER_ADJUSTMENT


def _reconciliation_adjustment_filter():
    """Filter selecting M6-08 discrepancy adjustment movements linked to part_issue_item rows."""
    return and_(
        stock_movement.c.issue_item_id.is_not(None),
        stock_movement.c.consumption_id.is_(None),
        stock_movement.c.return_item_id.is_(None),
        stock_movement.c.movement_type.in_(
            [StockMovementType.ADJUSTMENT.value, StockMovementType.DAMAGE.value]
        ),
    )


@dataclass(frozen=True, slots=True)
class TechnicianIdentityRecord:
    """Minimal projection of a staff user's linked technician profile."""

    technician_id: uuid.UUID
    user_id: uuid.UUID
    employee_code: str
    employment_status: str


@dataclass(frozen=True, slots=True)
class IssueItemReconciliationRecord:
    """Derived reconciliation totals for one part_issue_item."""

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
    technician_id: uuid.UUID
    technician_employee_code: str
    technician_name: str
    issued_at: datetime
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    returned_good_quantity: Decimal
    returned_damaged_quantity: Decimal
    returned_defective_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    outstanding_quantity: Decimal
    is_reconciled: bool


@dataclass(frozen=True, slots=True)
class ConsumptionTraceRecord:
    """Source consumption entry for reconciliation traceability."""

    consumption_id: uuid.UUID
    consumed_quantity: Decimal
    recorded_by_user_id: uuid.UUID
    consumed_at: datetime
    movement_id: uuid.UUID | None
    notes: str | None


@dataclass(frozen=True, slots=True)
class ReturnTraceRecord:
    """Source return entry for reconciliation traceability."""

    part_return_id: uuid.UUID
    return_item_id: uuid.UUID
    returned_quantity: Decimal
    item_condition: PartReturnItemCondition
    restocked_to_shop: bool
    received_by_user_id: uuid.UUID
    returned_at: datetime
    movement_id: uuid.UUID | None
    movement_type: StockMovementType | None
    notes: str | None


@dataclass(frozen=True, slots=True)
class DiscrepancyAdjustmentTraceRecord:
    """Source Manager-authorized discrepancy adjustment entry."""

    movement_id: uuid.UUID
    movement_type: StockMovementType
    discrepancy_type: ReconciliationDiscrepancyType
    adjusted_quantity: Decimal
    performed_by_user_id: uuid.UUID
    performed_by_user_name: str
    created_at: datetime
    reference_note: str | None


@dataclass(frozen=True, slots=True)
class IssueItemReconciliationDetailRecord(IssueItemReconciliationRecord):
    """Full reconciliation breakdown including every source transaction."""

    consumptions: tuple[ConsumptionTraceRecord, ...]
    returns: tuple[ReturnTraceRecord, ...]
    adjustments: tuple[DiscrepancyAdjustmentTraceRecord, ...]


@dataclass(frozen=True, slots=True)
class ReconciliationAdjustmentRecord:
    """Persisted discrepancy adjustment movement with updated reconciliation totals."""

    movement_id: uuid.UUID
    movement_type: StockMovementType
    discrepancy_type: ReconciliationDiscrepancyType
    issue_item_id: uuid.UUID
    part_issue_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    part_id: uuid.UUID
    sku: str
    part_name: str
    technician_id: uuid.UUID
    technician_employee_code: str
    technician_name: str
    adjusted_quantity: Decimal
    performed_by_user_id: uuid.UUID
    performed_by_user_name: str
    created_at: datetime
    reference_note: str | None
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    outstanding_quantity: Decimal
    is_reconciled: bool


@dataclass(frozen=True, slots=True)
class TechnicianCustodySummaryRecord:
    """Aggregated custody report for a single technician."""

    technician_id: uuid.UUID
    technician_employee_code: str
    technician_name: str
    employment_status: str
    total_issue_items: int
    unresolved_issue_items: int
    unresolved_issue_count: int
    total_issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    total_outstanding_quantity: Decimal
    items: tuple[IssueItemReconciliationRecord, ...]


@dataclass(frozen=True, slots=True)
class UnresolvedPartIssueSummaryRecord:
    """Issue batch containing unresolved outstanding items."""

    part_issue_id: uuid.UUID
    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    job_status: str
    technician_id: uuid.UUID
    technician_employee_code: str
    technician_name: str
    issued_at: datetime
    total_items: int
    unresolved_item_count: int
    total_issued_quantity: Decimal
    total_outstanding_quantity: Decimal
    items: tuple[IssueItemReconciliationRecord, ...]


@dataclass(frozen=True, slots=True)
class JobClosureReconciliationRecord:
    """Job closure reconciliation gate evaluation."""

    job_id: uuid.UUID
    job_number: str
    job_status: str
    can_close_job: bool
    is_reconciled: bool
    total_issue_items: int
    unresolved_issue_count: int
    unresolved_item_count: int
    total_issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    total_outstanding_quantity: Decimal
    blocking_reason: str | None
    unresolved_items: tuple[IssueItemReconciliationRecord, ...]


class SqlAlchemyPartsReconciliationRepository:
    """Transaction-safe SQLAlchemy repository for M6-08 custody & reconciliation."""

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

    def _aggregate_issue_item_totals(
        self,
        issue_item_ids: Sequence[uuid.UUID],
    ) -> tuple[
        dict[uuid.UUID, Decimal],
        dict[uuid.UUID, tuple[Decimal, Decimal, Decimal, Decimal]],
        dict[uuid.UUID, Decimal],
    ]:
        """Compute consumed, returned (good/damaged/defective/total), and adjusted maps."""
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
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    part_return_item.c.item_condition
                                    == PartReturnItemCondition.GOOD.value,
                                    part_return_item.c.returned_quantity,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("good_total"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    part_return_item.c.item_condition
                                    == PartReturnItemCondition.DAMAGED.value,
                                    part_return_item.c.returned_quantity,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("damaged_total"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    part_return_item.c.item_condition
                                    == PartReturnItemCondition.DEFECTIVE.value,
                                    part_return_item.c.returned_quantity,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("defective_total"),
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
                        _reconciliation_adjustment_filter(),
                    )
                )
                .group_by(stock_movement.c.issue_item_id)
            )
            .mappings()
            .all()
        )

        consumed_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in consumed_rows}
        returned_map = {
            row["issue_item_id"]: (
                _quantize_qty(row["good_total"]),
                _quantize_qty(row["damaged_total"]),
                _quantize_qty(row["defective_total"]),
                _quantize_qty(row["total"]),
            )
            for row in returned_rows
        }
        adjusted_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in adjusted_rows}
        return consumed_map, returned_map, adjusted_map

    def _base_issue_item_select(self) -> Any:
        return select(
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
            part_issue.c.issued_to_technician_id.label("technician_id"),
            technician.c.employee_code.label("technician_employee_code"),
            technician.c.employment_status.label("employment_status"),
            AppUser.full_name.label("technician_name"),
            part_issue.c.issued_at,
            part_issue_item.c.issued_quantity,
        ).select_from(
            part_issue_item.join(
                part_issue,
                part_issue.c.part_issue_id == part_issue_item.c.part_issue_id,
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

    def _build_reconciliation_records(
        self,
        rows: Sequence[Mapping[str, Any]],
    ) -> list[IssueItemReconciliationRecord]:
        if not rows:
            return []
        issue_item_ids = [row["issue_item_id"] for row in rows]
        consumed_map, returned_map, adjusted_map = self._aggregate_issue_item_totals(issue_item_ids)
        records: list[IssueItemReconciliationRecord] = []
        for row in rows:
            iid = row["issue_item_id"]
            issued_qty = _quantize_qty(row["issued_quantity"])
            total_consumed = consumed_map.get(iid, Decimal("0.000"))
            good_qty, damaged_qty, defective_qty, total_returned = returned_map.get(
                iid,
                (Decimal("0.000"), Decimal("0.000"), Decimal("0.000"), Decimal("0.000")),
            )
            total_adjusted = adjusted_map.get(iid, Decimal("0.000"))
            outstanding = max(
                Decimal("0.000"),
                _quantize_qty(issued_qty - total_consumed - total_returned - total_adjusted),
            )
            issued_at = _ensure_utc(row["issued_at"])
            assert issued_at is not None
            records.append(
                IssueItemReconciliationRecord(
                    issue_item_id=iid,
                    part_issue_id=row["part_issue_id"],
                    part_request_id=row["part_request_id"],
                    job_id=row["job_id"],
                    job_number=row["job_number"],
                    job_status=row["job_status"],
                    part_id=row["part_id"],
                    sku=row["sku"],
                    part_name=row["part_name"],
                    unit_of_measure=row["unit_of_measure"],
                    technician_id=row["technician_id"],
                    technician_employee_code=row["technician_employee_code"],
                    technician_name=row["technician_name"],
                    issued_at=issued_at,
                    issued_quantity=issued_qty,
                    total_consumed_quantity=total_consumed,
                    returned_good_quantity=good_qty,
                    returned_damaged_quantity=damaged_qty,
                    returned_defective_quantity=defective_qty,
                    total_returned_quantity=total_returned,
                    total_adjusted_quantity=total_adjusted,
                    outstanding_quantity=outstanding,
                    is_reconciled=(outstanding == Decimal("0.000")),
                )
            )
        return records

    def list_issue_item_reconciliations(
        self,
        *,
        technician_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        part_issue_id: uuid.UUID | None = None,
        part_id: uuid.UUID | None = None,
        unresolved_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[IssueItemReconciliationRecord], int]:
        """Return paginated reconciliation records for issued items with optional filters."""
        conditions = []
        if technician_id is not None:
            conditions.append(part_issue.c.issued_to_technician_id == technician_id)
        if job_id is not None:
            conditions.append(part_request.c.job_id == job_id)
        if part_issue_id is not None:
            conditions.append(part_issue_item.c.part_issue_id == part_issue_id)
        if part_id is not None:
            conditions.append(part_request_item.c.part_id == part_id)

        stmt = self._base_issue_item_select()
        if conditions:
            stmt = stmt.where(and_(*conditions))
        stmt = stmt.order_by(
            desc(part_issue.c.issued_at),
            part.c.sku.asc(),
            part_issue_item.c.issue_item_id.asc(),
        )
        all_rows = self._db.execute(stmt).mappings().all()
        all_records = self._build_reconciliation_records(all_rows)
        if unresolved_only:
            all_records = [rec for rec in all_records if not rec.is_reconciled]

        total = len(all_records)
        offset = (page - 1) * page_size
        return all_records[offset : offset + page_size], total

    def get_issue_item_reconciliation_detail(
        self,
        issue_item_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
    ) -> IssueItemReconciliationDetailRecord | None:
        """Fetch traceable reconciliation details with all source transactions."""
        conditions = [part_issue_item.c.issue_item_id == issue_item_id]
        if technician_id is not None:
            conditions.append(part_issue.c.issued_to_technician_id == technician_id)
        row = (
            self._db.execute(self._base_issue_item_select().where(and_(*conditions)))
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None

        base = self._build_reconciliation_records([row])[0]

        cons_rows = (
            self._db.execute(
                select(
                    part_consumption.c.consumption_id,
                    part_consumption.c.consumed_quantity,
                    part_consumption.c.recorded_by_user_id,
                    part_consumption.c.consumed_at,
                    part_consumption.c.notes,
                    stock_movement.c.movement_id,
                )
                .select_from(
                    part_consumption.outerjoin(
                        stock_movement,
                        and_(
                            stock_movement.c.consumption_id == part_consumption.c.consumption_id,
                            stock_movement.c.movement_type == StockMovementType.CONSUMPTION.value,
                        ),
                    )
                )
                .where(part_consumption.c.issue_item_id == issue_item_id)
                .order_by(
                    part_consumption.c.consumed_at.asc(), part_consumption.c.consumption_id.asc()
                )
            )
            .mappings()
            .all()
        )
        consumptions = tuple(
            ConsumptionTraceRecord(
                consumption_id=r["consumption_id"],
                consumed_quantity=_quantize_qty(r["consumed_quantity"]),
                recorded_by_user_id=r["recorded_by_user_id"],
                consumed_at=_ensure_utc(r["consumed_at"]) or datetime.now(UTC),
                movement_id=r["movement_id"],
                notes=r["notes"],
            )
            for r in cons_rows
        )

        ret_rows = (
            self._db.execute(
                select(
                    part_return.c.part_return_id,
                    part_return_item.c.return_item_id,
                    part_return_item.c.returned_quantity,
                    part_return_item.c.item_condition,
                    part_return.c.received_by_user_id,
                    part_return.c.returned_at,
                    part_return_item.c.notes,
                    stock_movement.c.movement_id,
                    stock_movement.c.movement_type,
                )
                .select_from(
                    part_return_item.join(
                        part_return,
                        part_return.c.part_return_id == part_return_item.c.part_return_id,
                    ).outerjoin(
                        stock_movement,
                        and_(
                            stock_movement.c.return_item_id == part_return_item.c.return_item_id,
                            stock_movement.c.movement_type.in_(
                                [StockMovementType.RETURN.value, StockMovementType.DAMAGE.value]
                            ),
                        ),
                    )
                )
                .where(part_return_item.c.issue_item_id == issue_item_id)
                .order_by(part_return.c.returned_at.asc(), part_return_item.c.return_item_id.asc())
            )
            .mappings()
            .all()
        )
        returns = tuple(
            ReturnTraceRecord(
                part_return_id=r["part_return_id"],
                return_item_id=r["return_item_id"],
                returned_quantity=_quantize_qty(r["returned_quantity"]),
                item_condition=PartReturnItemCondition(r["item_condition"]),
                restocked_to_shop=(
                    PartReturnItemCondition(r["item_condition"]) == PartReturnItemCondition.GOOD
                ),
                received_by_user_id=r["received_by_user_id"],
                returned_at=_ensure_utc(r["returned_at"]) or datetime.now(UTC),
                movement_id=r["movement_id"],
                movement_type=StockMovementType(r["movement_type"]) if r["movement_type"] else None,
                notes=r["notes"],
            )
            for r in ret_rows
        )

        adj_rows = (
            self._db.execute(
                select(
                    stock_movement.c.movement_id,
                    stock_movement.c.movement_type,
                    stock_movement.c.quantity,
                    stock_movement.c.performed_by_user_id,
                    AppUser.full_name.label("performed_by_user_name"),
                    stock_movement.c.created_at,
                    stock_movement.c.reference_note,
                )
                .select_from(
                    stock_movement.join(
                        AppUser, AppUser.user_id == stock_movement.c.performed_by_user_id
                    )
                )
                .where(
                    and_(
                        stock_movement.c.issue_item_id == issue_item_id,
                        _reconciliation_adjustment_filter(),
                    )
                )
                .order_by(stock_movement.c.created_at.asc(), stock_movement.c.movement_id.asc())
            )
            .mappings()
            .all()
        )
        adjustments = tuple(
            DiscrepancyAdjustmentTraceRecord(
                movement_id=r["movement_id"],
                movement_type=StockMovementType(r["movement_type"]),
                discrepancy_type=_parse_discrepancy_type(
                    r["reference_note"], StockMovementType(r["movement_type"])
                ),
                adjusted_quantity=_quantize_qty(r["quantity"]),
                performed_by_user_id=r["performed_by_user_id"],
                performed_by_user_name=r["performed_by_user_name"],
                created_at=_ensure_utc(r["created_at"]) or datetime.now(UTC),
                reference_note=r["reference_note"],
            )
            for r in adj_rows
        )

        return IssueItemReconciliationDetailRecord(
            issue_item_id=base.issue_item_id,
            part_issue_id=base.part_issue_id,
            part_request_id=base.part_request_id,
            job_id=base.job_id,
            job_number=base.job_number,
            job_status=base.job_status,
            part_id=base.part_id,
            sku=base.sku,
            part_name=base.part_name,
            unit_of_measure=base.unit_of_measure,
            technician_id=base.technician_id,
            technician_employee_code=base.technician_employee_code,
            technician_name=base.technician_name,
            issued_at=base.issued_at,
            issued_quantity=base.issued_quantity,
            total_consumed_quantity=base.total_consumed_quantity,
            returned_good_quantity=base.returned_good_quantity,
            returned_damaged_quantity=base.returned_damaged_quantity,
            returned_defective_quantity=base.returned_defective_quantity,
            total_returned_quantity=base.total_returned_quantity,
            total_adjusted_quantity=base.total_adjusted_quantity,
            outstanding_quantity=base.outstanding_quantity,
            is_reconciled=base.is_reconciled,
            consumptions=consumptions,
            returns=returns,
            adjustments=adjustments,
        )

    def get_technician_custody_report(
        self,
        *,
        technician_id: uuid.UUID | None = None,
        unresolved_only: bool = True,
    ) -> list[TechnicianCustodySummaryRecord]:
        """Build per-technician outstanding custody report from source transaction records."""
        stmt = self._base_issue_item_select()
        if technician_id is not None:
            stmt = stmt.where(part_issue.c.issued_to_technician_id == technician_id)
        stmt = stmt.order_by(
            technician.c.employee_code.asc(),
            desc(part_issue.c.issued_at),
            part.c.sku.asc(),
            part_issue_item.c.issue_item_id.asc(),
        )
        rows = self._db.execute(stmt).mappings().all()
        if not rows:
            return []

        emp_status_by_tech = {row["technician_id"]: row["employment_status"] for row in rows}
        all_items = self._build_reconciliation_records(rows)
        grouped: dict[uuid.UUID, list[IssueItemReconciliationRecord]] = {}
        for item in all_items:
            grouped.setdefault(item.technician_id, []).append(item)

        reports: list[TechnicianCustodySummaryRecord] = []
        for tid, tech_items in grouped.items():
            unresolved = [it for it in tech_items if not it.is_reconciled]
            if unresolved_only and not unresolved:
                continue
            visible_items = unresolved if unresolved_only else tech_items
            first = tech_items[0]
            reports.append(
                TechnicianCustodySummaryRecord(
                    technician_id=tid,
                    technician_employee_code=first.technician_employee_code,
                    technician_name=first.technician_name,
                    employment_status=emp_status_by_tech[tid],
                    total_issue_items=len(tech_items),
                    unresolved_issue_items=len(unresolved),
                    unresolved_issue_count=len({it.part_issue_id for it in unresolved}),
                    total_issued_quantity=_quantize_qty(
                        sum((it.issued_quantity for it in tech_items), Decimal("0.000"))
                    ),
                    total_consumed_quantity=_quantize_qty(
                        sum((it.total_consumed_quantity for it in tech_items), Decimal("0.000"))
                    ),
                    total_returned_quantity=_quantize_qty(
                        sum((it.total_returned_quantity for it in tech_items), Decimal("0.000"))
                    ),
                    total_adjusted_quantity=_quantize_qty(
                        sum((it.total_adjusted_quantity for it in tech_items), Decimal("0.000"))
                    ),
                    total_outstanding_quantity=_quantize_qty(
                        sum((it.outstanding_quantity for it in tech_items), Decimal("0.000"))
                    ),
                    items=tuple(visible_items),
                )
            )
        return reports

    def list_unresolved_part_issues(
        self,
        *,
        technician_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[UnresolvedPartIssueSummaryRecord], int]:
        """Identify part_issue batches that still have unresolved outstanding quantities."""
        conditions = []
        if technician_id is not None:
            conditions.append(part_issue.c.issued_to_technician_id == technician_id)
        if job_id is not None:
            conditions.append(part_request.c.job_id == job_id)

        stmt = self._base_issue_item_select()
        if conditions:
            stmt = stmt.where(and_(*conditions))
        stmt = stmt.order_by(
            desc(part_issue.c.issued_at),
            desc(part_issue.c.part_issue_id),
            part.c.sku.asc(),
        )
        rows = self._db.execute(stmt).mappings().all()
        all_items = self._build_reconciliation_records(rows)

        grouped: dict[uuid.UUID, list[IssueItemReconciliationRecord]] = {}
        for item in all_items:
            grouped.setdefault(item.part_issue_id, []).append(item)

        summaries: list[UnresolvedPartIssueSummaryRecord] = []
        for pid, issue_items in grouped.items():
            unresolved = [it for it in issue_items if not it.is_reconciled]
            if not unresolved:
                continue
            first = issue_items[0]
            summaries.append(
                UnresolvedPartIssueSummaryRecord(
                    part_issue_id=pid,
                    part_request_id=first.part_request_id,
                    job_id=first.job_id,
                    job_number=first.job_number,
                    job_status=first.job_status,
                    technician_id=first.technician_id,
                    technician_employee_code=first.technician_employee_code,
                    technician_name=first.technician_name,
                    issued_at=first.issued_at,
                    total_items=len(issue_items),
                    unresolved_item_count=len(unresolved),
                    total_issued_quantity=_quantize_qty(
                        sum((it.issued_quantity for it in issue_items), Decimal("0.000"))
                    ),
                    total_outstanding_quantity=_quantize_qty(
                        sum((it.outstanding_quantity for it in unresolved), Decimal("0.000"))
                    ),
                    items=tuple(unresolved),
                )
            )

        total = len(summaries)
        offset = (page - 1) * page_size
        return summaries[offset : offset + page_size], total

    def create_discrepancy_adjustment(
        self,
        *,
        manager_user_id: uuid.UUID,
        manager_user_name: str,
        issue_item_id: uuid.UUID,
        adjustment_quantity: Decimal,
        discrepancy_type: ReconciliationDiscrepancyType,
        reason: str,
        reference_code: str | None = None,
        audit_callback: Callable[[ReconciliationAdjustmentRecord], None] | None = None,
    ) -> ReconciliationAdjustmentRecord:
        """Atomically record a Manager-approved discrepancy adjustment for unresolved custody.

        Never alters usable SHOP ``stock_balance`` (already deducted at M6-05 issue time);
        writes an append-only ``stock_movement`` (``DAMAGE`` or ``ADJUSTMENT`` with
        ``issue_item_id`` set and ``consumption_id = return_item_id = NULL``) plus an
        atomic ``audit_log`` row in one transaction.
        """
        if (
            isinstance(adjustment_quantity, bool)
            or not isinstance(adjustment_quantity, Decimal)
            or not adjustment_quantity.is_finite()
            or adjustment_quantity <= Decimal("0")
        ):
            raise BusinessRuleError(
                "Adjustment quantity must be a finite decimal greater than zero.",
                code="INVALID_ADJUSTMENT_QUANTITY",
            )
        exponent = adjustment_quantity.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -3:
            raise BusinessRuleError(
                "Adjustment quantity supports at most 3 decimal places.",
                code="INVALID_ADJUSTMENT_QUANTITY",
            )

        qty = _quantize_qty(adjustment_quantity)
        is_pg = self._is_postgresql()
        lock_key = f"serviceflow:parts_reconciliation:issue_item:{issue_item_id}"

        try:
            with _reconciliation_advisory_lock(self._db, lock_key):
                line_stmt = (
                    select(
                        part_issue_item.c.issue_item_id,
                        part_issue_item.c.part_issue_id,
                        part_issue_item.c.issued_quantity,
                        part_issue.c.source_location_id,
                        part_issue.c.issued_to_technician_id,
                        part_request.c.job_id,
                        service_job.c.job_number,
                        part_request_item.c.part_id,
                        part.c.sku,
                        part.c.part_name,
                        technician.c.employee_code.label("technician_employee_code"),
                        AppUser.full_name.label("technician_name"),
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
                        .join(
                            technician,
                            technician.c.technician_id == part_issue.c.issued_to_technician_id,
                        )
                        .join(AppUser, AppUser.user_id == technician.c.user_id)
                    )
                    .where(part_issue_item.c.issue_item_id == issue_item_id)
                )
                if is_pg:
                    line_stmt = line_stmt.with_for_update(of=part_issue_item)
                line_row = self._db.execute(line_stmt).mappings().one_or_none()
                if line_row is None:
                    raise NotFoundError(
                        "Issued part line item not found.",
                        code="ISSUE_ITEM_NOT_FOUND",
                    )

                if reference_code is not None:
                    ref_prefix = f"[REF:{reference_code}]"
                    escaped_prefix = f"{_escape_like(ref_prefix.lower())}%"
                    dup_stmt = select(stock_movement.c.movement_id).where(
                        and_(
                            stock_movement.c.issue_item_id == issue_item_id,
                            _reconciliation_adjustment_filter(),
                            func.lower(stock_movement.c.reference_note).like(
                                escaped_prefix, escape="\\"
                            ),
                        )
                    )
                    if self._db.execute(dup_stmt).first() is not None:
                        raise ConflictError(
                            f"A reconciliation adjustment with reference code '{reference_code}' "
                            "has already been recorded for this issue item.",
                            code="DUPLICATE_RECONCILIATION_ADJUSTMENT",
                        )

                consumed_map, returned_map, adjusted_map = self._aggregate_issue_item_totals(
                    [issue_item_id]
                )
                issued_qty = _quantize_qty(line_row["issued_quantity"])
                total_consumed = consumed_map.get(issue_item_id, Decimal("0.000"))
                total_returned = returned_map.get(
                    issue_item_id,
                    (Decimal("0.000"), Decimal("0.000"), Decimal("0.000"), Decimal("0.000")),
                )[3]
                prev_adjusted = adjusted_map.get(issue_item_id, Decimal("0.000"))
                outstanding_before = _quantize_qty(
                    issued_qty - total_consumed - total_returned - prev_adjusted
                )

                if outstanding_before <= Decimal("0.000"):
                    raise ConflictError(
                        "No outstanding custody quantity remains to reconcile for this item.",
                        code="NO_OUTSTANDING_QUANTITY",
                    )
                if qty > outstanding_before:
                    raise BusinessRuleError(
                        "Adjustment quantity exceeds outstanding custody quantity.",
                        code="ADJUSTMENT_QUANTITY_EXCEEDS_OUTSTANDING",
                    )

                mv_type = (
                    StockMovementType.DAMAGE
                    if discrepancy_type == ReconciliationDiscrepancyType.DAMAGED_WRITE_OFF
                    else StockMovementType.ADJUSTMENT
                )
                recon_tag = f"[RECON:{discrepancy_type.value}]"
                if reference_code is not None:
                    reference_note = f"[REF:{reference_code}] {recon_tag} {reason}"
                else:
                    reference_note = f"{recon_tag} {reason}"

                now_utc = datetime.now(UTC)
                movement_id = uuid.uuid4()
                self._db.execute(
                    insert(stock_movement).values(
                        movement_id=movement_id,
                        part_id=line_row["part_id"],
                        from_location_id=line_row["source_location_id"],
                        to_location_id=None,
                        related_job_id=line_row["job_id"],
                        issue_item_id=issue_item_id,
                        consumption_id=None,
                        return_item_id=None,
                        performed_by_user_id=manager_user_id,
                        movement_type=mv_type.value,
                        quantity=qty,
                        reference_note=reference_note,
                        created_at=now_utc,
                    )
                )

                new_total_adjusted = _quantize_qty(prev_adjusted + qty)
                outstanding_after = max(
                    Decimal("0.000"),
                    _quantize_qty(
                        issued_qty - total_consumed - total_returned - new_total_adjusted
                    ),
                )
                created = ReconciliationAdjustmentRecord(
                    movement_id=movement_id,
                    movement_type=mv_type,
                    discrepancy_type=discrepancy_type,
                    issue_item_id=issue_item_id,
                    part_issue_id=line_row["part_issue_id"],
                    job_id=line_row["job_id"],
                    job_number=line_row["job_number"],
                    part_id=line_row["part_id"],
                    sku=line_row["sku"],
                    part_name=line_row["part_name"],
                    technician_id=line_row["issued_to_technician_id"],
                    technician_employee_code=line_row["technician_employee_code"],
                    technician_name=line_row["technician_name"],
                    adjusted_quantity=qty,
                    performed_by_user_id=manager_user_id,
                    performed_by_user_name=manager_user_name,
                    created_at=now_utc,
                    reference_note=reference_note,
                    issued_quantity=issued_qty,
                    total_consumed_quantity=total_consumed,
                    total_returned_quantity=total_returned,
                    total_adjusted_quantity=new_total_adjusted,
                    outstanding_quantity=outstanding_after,
                    is_reconciled=(outstanding_after == Decimal("0.000")),
                )

                if audit_callback is not None:
                    audit_callback(created)

                self._db.commit()
                return created
        except IntegrityError as exc:
            self._db.rollback()
            raise ConflictError(
                "Reconciliation adjustment could not be saved due to a data integrity constraint.",
                code="RECONCILIATION_INTEGRITY_ERROR",
            ) from exc
        except Exception:
            self._db.rollback()
            raise

    def evaluate_job_closure_reconciliation(
        self,
        job_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
        lock_for_closure: bool = False,
    ) -> JobClosureReconciliationRecord | None:
        """Evaluate whether a service job satisfies the mandatory parts reconciliation gate.

        When ``lock_for_closure=True`` (used by M4 job closure inside a transaction), acquires
        ``FOR SHARE`` on ``service_job`` and ``FOR UPDATE`` on all ``part_issue_item`` rows for
        the job in deterministic order before computing live outstanding quantities.
        """
        is_pg = self._is_postgresql()
        job_stmt = select(
            service_job.c.job_id,
            service_job.c.job_number,
            service_job.c.current_status,
        ).where(service_job.c.job_id == job_id)
        if lock_for_closure and is_pg:
            job_stmt = job_stmt.with_for_update(read=True)
        job_row = self._db.execute(job_stmt).mappings().one_or_none()
        if job_row is None:
            return None

        if technician_id is not None:
            is_assigned = (
                self._db.execute(
                    select(technician_assignment.c.assignment_id).where(
                        and_(
                            technician_assignment.c.job_id == job_id,
                            technician_assignment.c.technician_id == technician_id,
                        )
                    )
                ).first()
                is not None
            )
            has_issue = (
                self._db.execute(
                    select(part_issue.c.part_issue_id)
                    .select_from(
                        part_issue.join(
                            part_request,
                            part_request.c.part_request_id == part_issue.c.part_request_id,
                        )
                    )
                    .where(
                        and_(
                            part_request.c.job_id == job_id,
                            part_issue.c.issued_to_technician_id == technician_id,
                        )
                    )
                ).first()
                is not None
            )
            if not is_assigned and not has_issue:
                return None

        items_stmt = (
            self._base_issue_item_select()
            .where(part_request.c.job_id == job_id)
            .order_by(part_issue_item.c.issue_item_id.asc())
        )
        if lock_for_closure and is_pg:
            items_stmt = items_stmt.with_for_update(of=part_issue_item)
        item_rows = self._db.execute(items_stmt).mappings().all()
        items = self._build_reconciliation_records(item_rows)

        unresolved = [it for it in items if not it.is_reconciled]
        total_issued = _quantize_qty(sum((it.issued_quantity for it in items), Decimal("0.000")))
        total_consumed = _quantize_qty(
            sum((it.total_consumed_quantity for it in items), Decimal("0.000"))
        )
        total_returned = _quantize_qty(
            sum((it.total_returned_quantity for it in items), Decimal("0.000"))
        )
        total_adjusted = _quantize_qty(
            sum((it.total_adjusted_quantity for it in items), Decimal("0.000"))
        )
        total_outstanding = _quantize_qty(
            sum((it.outstanding_quantity for it in unresolved), Decimal("0.000"))
        )
        is_reconciled = len(unresolved) == 0
        unresolved_issue_count = len({it.part_issue_id for it in unresolved})
        blocking_reason = (
            None
            if is_reconciled
            else (
                f"Job {job_row['job_number']} cannot be closed: {len(unresolved)} issued part "
                f"line(s) across {unresolved_issue_count} issue batch(es) still have "
                f"{total_outstanding} outstanding custody quantity."
            )
        )
        return JobClosureReconciliationRecord(
            job_id=job_row["job_id"],
            job_number=job_row["job_number"],
            job_status=job_row["current_status"],
            can_close_job=is_reconciled,
            is_reconciled=is_reconciled,
            total_issue_items=len(items),
            unresolved_issue_count=unresolved_issue_count,
            unresolved_item_count=len(unresolved),
            total_issued_quantity=total_issued,
            total_consumed_quantity=total_consumed,
            total_returned_quantity=total_returned,
            total_adjusted_quantity=total_adjusted,
            total_outstanding_quantity=total_outstanding,
            blocking_reason=blocking_reason,
            unresolved_items=tuple(unresolved),
        )
