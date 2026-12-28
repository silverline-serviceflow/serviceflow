"""Read-only stock movement history ledger and inventory report endpoints (M6-09)."""

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.dependencies import (
    InventoryReportsServiceDep,
    ManagementReportViewerDep,
)
from app.api.query_params import DateRangeDep, PaginationDep
from app.schemas.common import PaginatedResponse
from app.schemas.inventory_reports import (
    LowStockReportItemResponse,
    StockByLocationReportItemResponse,
    StockMovementDetailResponse,
    TechnicianCustodyReportResponse,
)
from app.schemas.stock import StockMovementType

stock_movements_router = APIRouter(prefix="/stock-movements", tags=["Stock Movements"])
inventory_reports_router = APIRouter(prefix="/inventory-reports", tags=["Inventory Reports"])


@stock_movements_router.get(
    "",
    response_model=PaginatedResponse[StockMovementDetailResponse],
    status_code=status.HTTP_200_OK,
    summary="List chronological stock movement ledger",
)
def list_stock_movements(
    manager: ManagementReportViewerDep,
    service: InventoryReportsServiceDep,
    pagination: PaginationDep,
    date_range: DateRangeDep,
    part_id: UUID | None = Query(
        default=None,
        description="Filter movements by catalogue part ID.",
    ),
    stock_location_id: UUID | None = Query(
        default=None,
        description="Filter movements where from_location_id or to_location_id matches.",
    ),
    technician_id: UUID | None = Query(
        default=None,
        description="Filter movements linked to parts issued to this technician ID.",
    ),
    job_id: UUID | None = Query(
        default=None,
        description="Filter movements by related service job ID.",
    ),
    movement_type: StockMovementType | None = Query(
        default=None,
        description="Filter by movement type (RECEIPT, ISSUE, CONSUMPTION, RETURN, DAMAGE, etc.).",
    ),
) -> PaginatedResponse[StockMovementDetailResponse]:
    """Return read-only, paginated stock movement history (Manager only)."""
    start_utc, end_exclusive_utc = date_range.to_utc_bounds()
    records, total = service.list_stock_movements(
        actor=manager,
        part_id=part_id,
        stock_location_id=stock_location_id,
        technician_id=technician_id,
        job_id=job_id,
        movement_type=movement_type,
        start_inclusive_utc=start_utc,
        end_exclusive_utc=end_exclusive_utc,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[StockMovementDetailResponse.model_validate(r) for r in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@stock_movements_router.get(
    "/{movement_id}",
    response_model=StockMovementDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve details for a specific stock movement ledger entry",
)
def get_stock_movement(
    movement_id: UUID,
    manager: ManagementReportViewerDep,
    service: InventoryReportsServiceDep,
) -> StockMovementDetailResponse:
    """Return full traceability detail for one immutable stock movement row (Manager only)."""
    record = service.get_stock_movement(
        actor=manager,
        movement_id=movement_id,
    )
    return StockMovementDetailResponse.model_validate(record)


@inventory_reports_router.get(
    "/stock-by-location",
    response_model=PaginatedResponse[StockByLocationReportItemResponse],
    status_code=status.HTTP_200_OK,
    summary="Retrieve stock-by-location inventory report reconciled with movement ledger",
)
def get_stock_by_location_report(
    manager: ManagementReportViewerDep,
    service: InventoryReportsServiceDep,
    pagination: PaginationDep,
    part_id: UUID | None = Query(
        default=None,
        description="Optional filter by catalogue part ID.",
    ),
    stock_location_id: UUID | None = Query(
        default=None,
        description="Optional filter by stock location ID.",
    ),
    include_inactive_parts: bool = Query(
        default=False,
        description="When true, include deactivated catalogue parts.",
    ),
    non_zero_only: bool = Query(
        default=False,
        description="When true, include only rows with quantity_on_hand > 0.",
    ),
) -> PaginatedResponse[StockByLocationReportItemResponse]:
    """Return SHOP stock balances reconciled live against stock movements (Manager only)."""
    records, total = service.get_stock_by_location_report(
        actor=manager,
        part_id=part_id,
        stock_location_id=stock_location_id,
        include_inactive_parts=include_inactive_parts,
        non_zero_only=non_zero_only,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[StockByLocationReportItemResponse.model_validate(r) for r in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@inventory_reports_router.get(
    "/technician-custody",
    response_model=TechnicianCustodyReportResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve organization-wide technician outstanding custody report",
)
def get_technician_custody_report(
    manager: ManagementReportViewerDep,
    service: InventoryReportsServiceDep,
    technician_id: UUID | None = Query(
        default=None,
        description="Optional filter by technician ID.",
    ),
    unresolved_only: bool = Query(
        default=True,
        description="When true, include only technicians and items with unresolved custody.",
    ),
) -> TechnicianCustodyReportResponse:
    """Return technician outstanding custody report derived from source records (Manager only)."""
    report = service.get_technician_custody_report(
        actor=manager,
        technician_id=technician_id,
        unresolved_only=unresolved_only,
    )
    return TechnicianCustodyReportResponse.model_validate(report)


@inventory_reports_router.get(
    "/low-stock",
    response_model=PaginatedResponse[LowStockReportItemResponse],
    status_code=status.HTTP_200_OK,
    summary="Retrieve low-stock and reorder-level alert report",
)
def get_low_stock_report(
    manager: ManagementReportViewerDep,
    service: InventoryReportsServiceDep,
    pagination: PaginationDep,
    out_of_stock_only: bool = Query(
        default=False,
        description="When true, return only active parts with quantity_on_hand == 0.",
    ),
) -> PaginatedResponse[LowStockReportItemResponse]:
    """Return active parts at or below reorder_level at the common SHOP location (Manager only)."""
    records, total = service.get_low_stock_report(
        actor=manager,
        out_of_stock_only=out_of_stock_only,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[LowStockReportItemResponse.model_validate(r) for r in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )
