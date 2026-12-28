"""Read-only SQLAlchemy Core repository for M6-09 movement ledger & inventory reports."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, desc, func, or_, select
from sqlalchemy.orm import Session

from app.models.domain import (
    part,
    part_consumption,
    part_issue,
    part_issue_item,
    part_request_item,
    part_return_item,
    service_job,
    stock_balance,
    stock_location,
    stock_movement,
    technician,
)
from app.models.security import AppUser
from app.schemas.inventory_reports import LowStockSeverity
from app.schemas.stock import StockLocationType, StockMovementType

_QTY_QUANTUM = Decimal("0.001")


def _quantize_qty(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(_QTY_QUANTUM)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class StockMovementDetailRecord:
    """Read-only enriched stock movement ledger record."""

    movement_id: uuid.UUID
    movement_type: StockMovementType
    quantity: Decimal
    created_at: datetime
    reference_note: str | None
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    from_location_id: uuid.UUID | None
    from_location_name: str | None
    to_location_id: uuid.UUID | None
    to_location_name: str | None
    related_job_id: uuid.UUID | None
    job_number: str | None
    issue_item_id: uuid.UUID | None
    part_issue_id: uuid.UUID | None
    consumption_id: uuid.UUID | None
    return_item_id: uuid.UUID | None
    part_return_id: uuid.UUID | None
    technician_id: uuid.UUID | None
    technician_employee_code: str | None
    technician_name: str | None
    performed_by_user_id: uuid.UUID
    performed_by_user_name: str


@dataclass(frozen=True, slots=True)
class StockByLocationReportItemRecord:
    """Stock-by-location report row reconciled against the movement ledger."""

    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    part_is_active: bool
    reorder_level: Decimal
    stock_location_id: uuid.UUID
    location_name: str
    location_type: StockLocationType
    quantity_on_hand: Decimal
    ledger_net_quantity: Decimal
    reconciliation_delta: Decimal
    is_balanced: bool
    outstanding_custody_quantity: Decimal
    is_low_stock: bool
    updated_at: datetime | None


@dataclass(frozen=True, slots=True)
class LowStockReportItemRecord:
    """Active part at or below reorder_level at the common SHOP stock location."""

    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    stock_location_id: uuid.UUID | None
    location_name: str | None
    quantity_on_hand: Decimal
    reorder_level: Decimal
    shortfall_quantity: Decimal
    severity: LowStockSeverity
    has_balance_record: bool
    updated_at: datetime | None


class SqlAlchemyInventoryReportsRepository:
    """Read-only SQLAlchemy repository for M6-09 stock movement history & inventory reports."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _movement_base_select(self) -> tuple[Any, Any]:
        from_loc = stock_location.alias("from_stock_loc")
        to_loc = stock_location.alias("to_stock_loc")
        perf_user = AppUser.__table__.alias("performed_by_app_user")
        tech_user = AppUser.__table__.alias("tech_app_user")

        join_expr = (
            stock_movement.join(part, part.c.part_id == stock_movement.c.part_id)
            .join(perf_user, perf_user.c.user_id == stock_movement.c.performed_by_user_id)
            .outerjoin(from_loc, from_loc.c.stock_location_id == stock_movement.c.from_location_id)
            .outerjoin(to_loc, to_loc.c.stock_location_id == stock_movement.c.to_location_id)
            .outerjoin(service_job, service_job.c.job_id == stock_movement.c.related_job_id)
            .outerjoin(
                part_issue_item,
                part_issue_item.c.issue_item_id == stock_movement.c.issue_item_id,
            )
            .outerjoin(
                part_issue,
                part_issue.c.part_issue_id == part_issue_item.c.part_issue_id,
            )
            .outerjoin(
                technician,
                technician.c.technician_id == part_issue.c.issued_to_technician_id,
            )
            .outerjoin(tech_user, tech_user.c.user_id == technician.c.user_id)
            .outerjoin(
                part_return_item,
                part_return_item.c.return_item_id == stock_movement.c.return_item_id,
            )
        )
        stmt = select(
            stock_movement.c.movement_id,
            stock_movement.c.movement_type,
            stock_movement.c.quantity,
            stock_movement.c.created_at,
            stock_movement.c.reference_note,
            stock_movement.c.part_id,
            part.c.sku,
            part.c.part_name,
            part.c.unit_of_measure,
            stock_movement.c.from_location_id,
            from_loc.c.location_name.label("from_location_name"),
            stock_movement.c.to_location_id,
            to_loc.c.location_name.label("to_location_name"),
            stock_movement.c.related_job_id,
            service_job.c.job_number,
            stock_movement.c.issue_item_id,
            part_issue.c.part_issue_id,
            stock_movement.c.consumption_id,
            stock_movement.c.return_item_id,
            part_return_item.c.part_return_id,
            part_issue.c.issued_to_technician_id.label("technician_id"),
            technician.c.employee_code.label("technician_employee_code"),
            tech_user.c.full_name.label("technician_name"),
            stock_movement.c.performed_by_user_id,
            perf_user.c.full_name.label("performed_by_user_name"),
        ).select_from(join_expr)
        return stmt, join_expr

    def _to_movement_detail(self, row: Mapping[str, Any]) -> StockMovementDetailRecord:
        created_at = _ensure_utc(row["created_at"])
        assert created_at is not None
        return StockMovementDetailRecord(
            movement_id=row["movement_id"],
            movement_type=StockMovementType(row["movement_type"]),
            quantity=_quantize_qty(row["quantity"]),
            created_at=created_at,
            reference_note=row["reference_note"],
            part_id=row["part_id"],
            sku=row["sku"],
            part_name=row["part_name"],
            unit_of_measure=row["unit_of_measure"],
            from_location_id=row["from_location_id"],
            from_location_name=row["from_location_name"],
            to_location_id=row["to_location_id"],
            to_location_name=row["to_location_name"],
            related_job_id=row["related_job_id"],
            job_number=row["job_number"],
            issue_item_id=row["issue_item_id"],
            part_issue_id=row["part_issue_id"],
            consumption_id=row["consumption_id"],
            return_item_id=row["return_item_id"],
            part_return_id=row["part_return_id"],
            technician_id=row["technician_id"],
            technician_employee_code=row["technician_employee_code"],
            technician_name=row["technician_name"],
            performed_by_user_id=row["performed_by_user_id"],
            performed_by_user_name=row["performed_by_user_name"],
        )

    def _build_movement_conditions(
        self,
        *,
        part_id: uuid.UUID | None = None,
        stock_location_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        movement_type: StockMovementType | None = None,
        start_inclusive_utc: datetime | None = None,
        end_exclusive_utc: datetime | None = None,
    ) -> list[Any]:
        conditions: list[Any] = []
        if part_id is not None:
            conditions.append(stock_movement.c.part_id == part_id)
        if stock_location_id is not None:
            conditions.append(
                or_(
                    stock_movement.c.from_location_id == stock_location_id,
                    stock_movement.c.to_location_id == stock_location_id,
                )
            )
        if technician_id is not None:
            conditions.append(part_issue.c.issued_to_technician_id == technician_id)
        if job_id is not None:
            conditions.append(stock_movement.c.related_job_id == job_id)
        if movement_type is not None:
            conditions.append(stock_movement.c.movement_type == movement_type.value)
        if start_inclusive_utc is not None:
            conditions.append(stock_movement.c.created_at >= start_inclusive_utc)
        if end_exclusive_utc is not None:
            conditions.append(stock_movement.c.created_at < end_exclusive_utc)
        return conditions

    def list_stock_movements(
        self,
        *,
        part_id: uuid.UUID | None = None,
        stock_location_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        movement_type: StockMovementType | None = None,
        start_inclusive_utc: datetime | None = None,
        end_exclusive_utc: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[StockMovementDetailRecord], int]:
        """Return paginated chronological stock movement history with full filters."""
        stmt, join_expr = self._movement_base_select()
        conditions = self._build_movement_conditions(
            part_id=part_id,
            stock_location_id=stock_location_id,
            technician_id=technician_id,
            job_id=job_id,
            movement_type=movement_type,
            start_inclusive_utc=start_inclusive_utc,
            end_exclusive_utc=end_exclusive_utc,
        )
        count_stmt = select(func.count(stock_movement.c.movement_id)).select_from(join_expr)
        if conditions:
            where_clause = and_(*conditions)
            count_stmt = count_stmt.where(where_clause)
            stmt = stmt.where(where_clause)

        total = int(self._db.execute(count_stmt).scalar_one())
        if total == 0:
            return [], 0

        offset = (page - 1) * page_size
        rows = (
            self._db.execute(
                stmt.order_by(
                    desc(stock_movement.c.created_at),
                    desc(stock_movement.c.movement_id),
                )
                .offset(offset)
                .limit(page_size)
            )
            .mappings()
            .all()
        )
        return [self._to_movement_detail(row) for row in rows], total

    def get_stock_movement_by_id(
        self,
        movement_id: uuid.UUID,
    ) -> StockMovementDetailRecord | None:
        """Fetch a single stock movement ledger record by ID."""
        stmt, _ = self._movement_base_select()
        row = (
            self._db.execute(stmt.where(stock_movement.c.movement_id == movement_id))
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        return self._to_movement_detail(row)

    def _ledger_net_for_part_locations(
        self,
        pairs: Sequence[tuple[uuid.UUID, uuid.UUID]],
    ) -> dict[tuple[uuid.UUID, uuid.UUID], Decimal]:
        """Compute balance-affecting ledger net per (part_id, location_id).

        Under the single-SHOP stock policy:
        - Incoming to location: ``to_location_id = loc`` (RECEIPT, stock ADJUSTMENT increase,
          GOOD RETURN, TRANSFER in).
        - Outgoing from location affecting ``stock_balance``: ``from_location_id = loc`` where
          ``movement_type IN ('ISSUE', 'TRANSFER')`` OR
          ``(movement_type = 'ADJUSTMENT' AND issue_item_id IS NULL)``.
        Accountability-only rows (CONSUMPTION, DAMAGE, and M6-08 issue-linked discrepancy
        ADJUSTMENT) trace post-issue field custody without double-deducting SHOP balance.
        """
        if not pairs:
            return {}
        part_ids = list({p for p, _ in pairs})
        loc_ids = list({loc for _, loc in pairs})

        in_rows = (
            self._db.execute(
                select(
                    stock_movement.c.part_id,
                    stock_movement.c.to_location_id.label("loc_id"),
                    func.coalesce(func.sum(stock_movement.c.quantity), 0).label("total"),
                )
                .where(
                    and_(
                        stock_movement.c.part_id.in_(part_ids),
                        stock_movement.c.to_location_id.in_(loc_ids),
                    )
                )
                .group_by(stock_movement.c.part_id, stock_movement.c.to_location_id)
            )
            .mappings()
            .all()
        )
        out_rows = (
            self._db.execute(
                select(
                    stock_movement.c.part_id,
                    stock_movement.c.from_location_id.label("loc_id"),
                    func.coalesce(func.sum(stock_movement.c.quantity), 0).label("total"),
                )
                .where(
                    and_(
                        stock_movement.c.part_id.in_(part_ids),
                        stock_movement.c.from_location_id.in_(loc_ids),
                        or_(
                            stock_movement.c.movement_type.in_(
                                [StockMovementType.ISSUE.value, StockMovementType.TRANSFER.value]
                            ),
                            and_(
                                stock_movement.c.movement_type
                                == StockMovementType.ADJUSTMENT.value,
                                stock_movement.c.issue_item_id.is_(None),
                            ),
                        ),
                    )
                )
                .group_by(stock_movement.c.part_id, stock_movement.c.from_location_id)
            )
            .mappings()
            .all()
        )

        in_map = {(r["part_id"], r["loc_id"]): _quantize_qty(r["total"]) for r in in_rows}
        out_map = {(r["part_id"], r["loc_id"]): _quantize_qty(r["total"]) for r in out_rows}
        return {
            pair: _quantize_qty(
                in_map.get(pair, Decimal("0.000")) - out_map.get(pair, Decimal("0.000"))
            )
            for pair in pairs
        }

    def _outstanding_custody_by_part(
        self,
        part_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, Decimal]:
        """Compute total unresolved technician custody per part across all issued lines."""
        if not part_ids:
            return {}
        issue_rows = (
            self._db.execute(
                select(
                    part_issue_item.c.issue_item_id,
                    part_request_item.c.part_id,
                    part_issue_item.c.issued_quantity,
                )
                .select_from(
                    part_issue_item.join(
                        part_request_item,
                        part_request_item.c.request_item_id == part_issue_item.c.request_item_id,
                    )
                )
                .where(part_request_item.c.part_id.in_(part_ids))
            )
            .mappings()
            .all()
        )
        if not issue_rows:
            return {}

        issue_item_ids = [r["issue_item_id"] for r in issue_rows]
        cons_map = {
            r["issue_item_id"]: _quantize_qty(r["total"])
            for r in self._db.execute(
                select(
                    part_consumption.c.issue_item_id,
                    func.coalesce(func.sum(part_consumption.c.consumed_quantity), 0).label("total"),
                )
                .where(part_consumption.c.issue_item_id.in_(issue_item_ids))
                .group_by(part_consumption.c.issue_item_id)
            )
            .mappings()
            .all()
        }
        ret_map = {
            r["issue_item_id"]: _quantize_qty(r["total"])
            for r in self._db.execute(
                select(
                    part_return_item.c.issue_item_id,
                    func.coalesce(func.sum(part_return_item.c.returned_quantity), 0).label("total"),
                )
                .where(part_return_item.c.issue_item_id.in_(issue_item_ids))
                .group_by(part_return_item.c.issue_item_id)
            )
            .mappings()
            .all()
        }
        adj_map = {
            r["issue_item_id"]: _quantize_qty(r["total"])
            for r in self._db.execute(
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
        }

        totals: dict[uuid.UUID, Decimal] = {}
        for row in issue_rows:
            iid = row["issue_item_id"]
            pid = row["part_id"]
            outstanding = max(
                Decimal("0.000"),
                _quantize_qty(
                    _quantize_qty(row["issued_quantity"])
                    - cons_map.get(iid, Decimal("0.000"))
                    - ret_map.get(iid, Decimal("0.000"))
                    - adj_map.get(iid, Decimal("0.000"))
                ),
            )
            if outstanding > Decimal("0.000"):
                totals[pid] = _quantize_qty(totals.get(pid, Decimal("0.000")) + outstanding)
        return totals

    def list_stock_by_location_report(
        self,
        *,
        part_id: uuid.UUID | None = None,
        stock_location_id: uuid.UUID | None = None,
        include_inactive_parts: bool = False,
        non_zero_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[StockByLocationReportItemRecord], int]:
        """Return paginated stock-by-location report reconciled with the movement ledger."""
        filters: list[Any] = [stock_location.c.location_type == StockLocationType.SHOP.value]
        if part_id is not None:
            filters.append(stock_balance.c.part_id == part_id)
        if stock_location_id is not None:
            filters.append(stock_balance.c.stock_location_id == stock_location_id)
        if not include_inactive_parts:
            filters.append(part.c.is_active.is_(True))
        if non_zero_only:
            filters.append(stock_balance.c.quantity_on_hand > Decimal("0"))

        base_join = stock_balance.join(part, part.c.part_id == stock_balance.c.part_id).join(
            stock_location,
            stock_location.c.stock_location_id == stock_balance.c.stock_location_id,
        )
        total = int(
            self._db.execute(
                select(func.count()).select_from(base_join).where(and_(*filters))
            ).scalar_one()
        )
        if total == 0:
            return [], 0

        offset = (page - 1) * page_size
        rows = (
            self._db.execute(
                select(
                    stock_balance.c.part_id,
                    part.c.sku,
                    part.c.part_name,
                    part.c.unit_of_measure,
                    part.c.is_active.label("part_is_active"),
                    part.c.reorder_level,
                    stock_balance.c.stock_location_id,
                    stock_location.c.location_name,
                    stock_location.c.location_type,
                    stock_balance.c.quantity_on_hand,
                    stock_balance.c.updated_at,
                )
                .select_from(base_join)
                .where(and_(*filters))
                .order_by(part.c.sku.asc(), stock_location.c.location_name.asc())
                .offset(offset)
                .limit(page_size)
            )
            .mappings()
            .all()
        )

        pairs = [(r["part_id"], r["stock_location_id"]) for r in rows]
        part_ids = list({r["part_id"] for r in rows})
        ledger_map = self._ledger_net_for_part_locations(pairs)
        custody_map = self._outstanding_custody_by_part(part_ids)

        items: list[StockByLocationReportItemRecord] = []
        for row in rows:
            qty = _quantize_qty(row["quantity_on_hand"])
            reorder = _quantize_qty(row["reorder_level"])
            ledger_net = ledger_map.get(
                (row["part_id"], row["stock_location_id"]), Decimal("0.000")
            )
            delta = _quantize_qty(qty - ledger_net)
            items.append(
                StockByLocationReportItemRecord(
                    part_id=row["part_id"],
                    sku=row["sku"],
                    part_name=row["part_name"],
                    unit_of_measure=row["unit_of_measure"],
                    part_is_active=bool(row["part_is_active"]),
                    reorder_level=reorder,
                    stock_location_id=row["stock_location_id"],
                    location_name=row["location_name"],
                    location_type=StockLocationType(row["location_type"]),
                    quantity_on_hand=qty,
                    ledger_net_quantity=ledger_net,
                    reconciliation_delta=delta,
                    is_balanced=(delta == Decimal("0.000")),
                    outstanding_custody_quantity=custody_map.get(row["part_id"], Decimal("0.000")),
                    is_low_stock=(qty <= reorder),
                    updated_at=_ensure_utc(row["updated_at"]),
                )
            )
        return items, total

    def list_low_stock_report(
        self,
        *,
        out_of_stock_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[LowStockReportItemRecord], int]:
        """Return active catalogue parts at or below reorder_level at the common SHOP location."""
        shop_row = (
            self._db.execute(
                select(
                    stock_location.c.stock_location_id,
                    stock_location.c.location_name,
                ).where(stock_location.c.location_type == StockLocationType.SHOP.value)
            )
            .mappings()
            .first()
        )
        shop_id = shop_row["stock_location_id"] if shop_row is not None else None
        shop_name = shop_row["location_name"] if shop_row is not None else None

        if shop_id is not None:
            qty_expr = func.coalesce(stock_balance.c.quantity_on_hand, Decimal("0.000"))
            join_expr = part.outerjoin(
                stock_balance,
                and_(
                    stock_balance.c.part_id == part.c.part_id,
                    stock_balance.c.stock_location_id == shop_id,
                ),
            )
            has_bal_expr = case((stock_balance.c.part_id.is_not(None), True), else_=False)
            updated_col: Any = stock_balance.c.updated_at
        else:
            qty_expr = func.coalesce(None, Decimal("0.000"))
            join_expr = part
            has_bal_expr = case((part.c.part_id.is_(None), True), else_=False)
            updated_col = case((part.c.part_id.is_(None), part.c.created_at), else_=None)

        conditions: list[Any] = [part.c.is_active.is_(True)]
        if out_of_stock_only:
            conditions.append(qty_expr <= Decimal("0.000"))
        else:
            conditions.append(qty_expr <= part.c.reorder_level)

        rows = (
            self._db.execute(
                select(
                    part.c.part_id,
                    part.c.sku,
                    part.c.part_name,
                    part.c.unit_of_measure,
                    part.c.reorder_level,
                    qty_expr.label("quantity_on_hand"),
                    has_bal_expr.label("has_balance_record"),
                    updated_col.label("updated_at"),
                )
                .select_from(join_expr)
                .where(and_(*conditions))
                .order_by(part.c.sku.asc())
            )
            .mappings()
            .all()
        )

        records: list[LowStockReportItemRecord] = []
        for row in rows:
            qty = _quantize_qty(row["quantity_on_hand"])
            reorder = _quantize_qty(row["reorder_level"])
            shortfall = max(Decimal("0.000"), _quantize_qty(reorder - qty))
            if qty <= Decimal("0.000"):
                severity = LowStockSeverity.OUT_OF_STOCK
            elif qty < reorder:
                severity = LowStockSeverity.BELOW_REORDER_LEVEL
            else:
                severity = LowStockSeverity.AT_REORDER_LEVEL
            records.append(
                LowStockReportItemRecord(
                    part_id=row["part_id"],
                    sku=row["sku"],
                    part_name=row["part_name"],
                    unit_of_measure=row["unit_of_measure"],
                    stock_location_id=shop_id,
                    location_name=shop_name,
                    quantity_on_hand=qty,
                    reorder_level=reorder,
                    shortfall_quantity=shortfall,
                    severity=severity,
                    has_balance_record=bool(row["has_balance_record"]),
                    updated_at=_ensure_utc(row["updated_at"]),
                )
            )

        records.sort(key=lambda r: (-r.shortfall_quantity, r.quantity_on_hand, r.sku))
        total = len(records)
        offset = (page - 1) * page_size
        return records[offset : offset + page_size], total
