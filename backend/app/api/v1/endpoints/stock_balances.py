"""Stock balance lookup, opening-stock entry, and stock adjustment endpoints (M6-02)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import (
    SettingsDep,
    StockAdjusterDep,
    StockBalanceServiceDep,
)
from app.api.query_params import PaginationDep
from app.core.security import resolve_client_ip
from app.schemas.common import PaginatedResponse
from app.schemas.stock import (
    OpeningStockRequest,
    StockAdjustmentRequest,
    StockBalanceResponse,
    StockMovementResponse,
    StockMovementType,
    StockMutationResponse,
)

balances_router = APIRouter(prefix="/stock-balances", tags=["Stock Balances"])
adjustments_router = APIRouter(prefix="/stock-adjustments", tags=["Stock Adjustments"])


@balances_router.get(
    "",
    response_model=PaginatedResponse[StockBalanceResponse],
    status_code=status.HTTP_200_OK,
    summary="List stock balances",
)
def list_stock_balances(
    manager: StockAdjusterDep,
    service: StockBalanceServiceDep,
    pagination: PaginationDep,
    part_id: UUID | None = Query(
        default=None,
        description="Filter balances by part ID.",
    ),
    stock_location_id: UUID | None = Query(
        default=None,
        description="Filter balances by stock location ID.",
    ),
    non_zero_only: bool = Query(
        default=False,
        description="When true, return only balances with quantity_on_hand > 0.",
    ),
) -> PaginatedResponse[StockBalanceResponse]:
    """Return paginated stock balances for the common shop stock location (Manager only)."""
    records, total = service.list_balances(
        actor=manager,
        part_id=part_id,
        stock_location_id=stock_location_id,
        non_zero_only=non_zero_only,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[StockBalanceResponse.model_validate(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@balances_router.get(
    "/parts/{part_id}/locations/{stock_location_id}",
    response_model=StockBalanceResponse,
    status_code=status.HTTP_200_OK,
    summary="Look up stock balance by part and location",
)
def lookup_stock_balance(
    part_id: UUID,
    stock_location_id: UUID,
    manager: StockAdjusterDep,
    service: StockBalanceServiceDep,
) -> StockBalanceResponse:
    """Return the current stock balance for a specific part and stock location (Manager only)."""
    record = service.lookup_balance(
        actor=manager,
        part_id=part_id,
        stock_location_id=stock_location_id,
    )
    return StockBalanceResponse.model_validate(record)


@balances_router.post(
    "/opening-stock",
    response_model=StockMutationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record opening stock for a part at the common shop location",
)
def record_opening_stock(
    payload: OpeningStockRequest,
    request: Request,
    settings: SettingsDep,
    manager: StockAdjusterDep,
    service: StockBalanceServiceDep,
) -> StockMutationResponse:
    """Record initial opening stock atomically with a RECEIPT ledger movement (Manager only)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    result = service.record_opening_stock(
        actor=manager,
        part_id=payload.part_id,
        stock_location_id=payload.stock_location_id,
        quantity=payload.quantity,
        reason=payload.reason,
        client_ip=client_ip,
    )
    return StockMutationResponse.model_validate(result)


@adjustments_router.post(
    "",
    response_model=StockMutationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a Manager-authorized stock adjustment",
)
def create_stock_adjustment(
    payload: StockAdjustmentRequest,
    request: Request,
    settings: SettingsDep,
    manager: StockAdjusterDep,
    service: StockBalanceServiceDep,
) -> StockMutationResponse:
    """Apply an atomic stock adjustment against an existing opening balance (Manager only)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    result = service.record_adjustment(
        actor=manager,
        part_id=payload.part_id,
        stock_location_id=payload.stock_location_id,
        direction=payload.direction,
        quantity=payload.quantity,
        reason=payload.reason,
        reference_code=payload.reference_code,
        client_ip=client_ip,
    )
    return StockMutationResponse.model_validate(result)


@adjustments_router.get(
    "",
    response_model=PaginatedResponse[StockMovementResponse],
    status_code=status.HTTP_200_OK,
    summary="List opening-stock and adjustment ledger history",
)
def list_stock_adjustments(
    manager: StockAdjusterDep,
    service: StockBalanceServiceDep,
    pagination: PaginationDep,
    part_id: UUID | None = Query(
        default=None,
        description="Filter ledger entries by part ID.",
    ),
    stock_location_id: UUID | None = Query(
        default=None,
        description="Filter ledger entries involving a stock location ID.",
    ),
    movement_type: StockMovementType | None = Query(
        default=None,
        description="Filter by movement type (RECEIPT or ADJUSTMENT).",
    ),
) -> PaginatedResponse[StockMovementResponse]:
    """Return traceable opening-stock and stock-adjustment ledger history (Manager only)."""
    records, total = service.list_adjustment_history(
        actor=manager,
        part_id=part_id,
        stock_location_id=stock_location_id,
        movement_type=movement_type,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[StockMovementResponse.model_validate(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )
