"""Business logic for M6-09 stock movement history ledger and inventory reports."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.rbac import Permission, StaffRole, has_all_permissions, has_any_role
from app.repositories.inventory_reports import (
    LowStockReportItemRecord,
    SqlAlchemyInventoryReportsRepository,
    StockByLocationReportItemRecord,
    StockMovementDetailRecord,
)
from app.repositories.parts_reconciliation import (
    SqlAlchemyPartsReconciliationRepository,
    TechnicianCustodySummaryRecord,
)
from app.repositories.staff_users import StaffUserRecord
from app.schemas.stock import StockMovementType

_QTY_QUANTUM = Decimal("0.001")


def _require_inventory_report_viewer(actor: StaffUserRecord) -> None:
    """Enforce active Manager with Permission.REPORTS_MANAGEMENT_VIEW at the service layer."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active Managers can access inventory movement history and reports.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_any_role(actor.roles, (StaffRole.MANAGER,)) or not has_all_permissions(
        actor.roles,
        (Permission.REPORTS_MANAGEMENT_VIEW,),
    ):
        raise ForbiddenError(
            "Only authorized Managers can access inventory movement history and reports.",
            code="INSUFFICIENT_PERMISSIONS",
        )


@dataclass(frozen=True, slots=True)
class TechnicianCustodyReportEnvelope:
    """Aggregated technician custody report returned by M6-09 inventory reports."""

    generated_at: datetime
    unresolved_only: bool
    total_technicians: int
    total_unresolved_items: int
    total_outstanding_quantity: Decimal
    technicians: tuple[TechnicianCustodySummaryRecord, ...]


class InventoryReportsService:
    """Read-only service orchestrating M6-09 movement ledger and inventory reports."""

    def __init__(
        self,
        reports_repo: SqlAlchemyInventoryReportsRepository,
        reconciliation_repo: SqlAlchemyPartsReconciliationRepository,
    ) -> None:
        self._reports_repo = reports_repo
        self._reconciliation_repo = reconciliation_repo

    def list_stock_movements(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID | None = None,
        stock_location_id: UUID | None = None,
        technician_id: UUID | None = None,
        job_id: UUID | None = None,
        movement_type: StockMovementType | None = None,
        start_inclusive_utc: datetime | None = None,
        end_exclusive_utc: datetime | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[StockMovementDetailRecord], int]:
        """Return paginated, filtered chronological stock movement ledger (Manager only)."""
        _require_inventory_report_viewer(actor)
        return self._reports_repo.list_stock_movements(
            part_id=part_id,
            stock_location_id=stock_location_id,
            technician_id=technician_id,
            job_id=job_id,
            movement_type=movement_type,
            start_inclusive_utc=start_inclusive_utc,
            end_exclusive_utc=end_exclusive_utc,
            page=page,
            page_size=page_size,
        )

    def get_stock_movement(
        self,
        *,
        actor: StaffUserRecord,
        movement_id: UUID,
    ) -> StockMovementDetailRecord:
        """Fetch a single stock movement ledger entry (Manager only)."""
        _require_inventory_report_viewer(actor)
        record = self._reports_repo.get_stock_movement_by_id(movement_id)
        if record is None:
            raise NotFoundError(
                "Stock movement record not found.",
                code="STOCK_MOVEMENT_NOT_FOUND",
            )
        return record

    def get_stock_by_location_report(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID | None = None,
        stock_location_id: UUID | None = None,
        include_inactive_parts: bool = False,
        non_zero_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[StockByLocationReportItemRecord], int]:
        """Return stock-by-location report reconciled against stock movements (Manager only)."""
        _require_inventory_report_viewer(actor)
        return self._reports_repo.list_stock_by_location_report(
            part_id=part_id,
            stock_location_id=stock_location_id,
            include_inactive_parts=include_inactive_parts,
            non_zero_only=non_zero_only,
            page=page,
            page_size=page_size,
        )

    def get_technician_custody_report(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID | None = None,
        unresolved_only: bool = True,
    ) -> TechnicianCustodyReportEnvelope:
        """Return organization-wide technician outstanding custody report (Manager only)."""
        _require_inventory_report_viewer(actor)
        summaries = self._reconciliation_repo.get_technician_custody_report(
            technician_id=technician_id,
            unresolved_only=unresolved_only,
        )
        total_unresolved_items = sum(s.unresolved_issue_items for s in summaries)
        total_outstanding = sum(
            (s.total_outstanding_quantity for s in summaries),
            Decimal("0.000"),
        ).quantize(_QTY_QUANTUM)
        return TechnicianCustodyReportEnvelope(
            generated_at=datetime.now(UTC),
            unresolved_only=unresolved_only,
            total_technicians=len(summaries),
            total_unresolved_items=total_unresolved_items,
            total_outstanding_quantity=total_outstanding,
            technicians=tuple(summaries),
        )

    def get_low_stock_report(
        self,
        *,
        actor: StaffUserRecord,
        out_of_stock_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[LowStockReportItemRecord], int]:
        """Return active parts at or below reorder_level at the common SHOP location."""
        _require_inventory_report_viewer(actor)
        return self._reports_repo.list_low_stock_report(
            out_of_stock_only=out_of_stock_only,
            page=page,
            page_size=page_size,
        )
