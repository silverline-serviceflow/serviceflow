"""Common shop stock location endpoints (/api/v1/stock-locations/*)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import (
    SettingsDep,
    StockAdjusterDep,
    StockLocationServiceDep,
)
from app.api.query_params import PaginationDep, SearchQueryDep
from app.core.security import resolve_client_ip
from app.schemas.common import PaginatedResponse
from app.schemas.stock import (
    CreateStockLocationRequest,
    StockLocationResponse,
    UpdateStockLocationRequest,
)

router = APIRouter(prefix="/stock-locations", tags=["Stock Locations"])


@router.post(
    "",
    response_model=StockLocationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create the single common shop stock location",
)
def create_stock_location(
    payload: CreateStockLocationRequest,
    request: Request,
    settings: SettingsDep,
    manager: StockAdjusterDep,
    service: StockLocationServiceDep,
) -> StockLocationResponse:
    """Create the single common SHOP stock location (Manager only)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    record = service.create_shop_location(
        actor=manager,
        location_name=payload.location_name,
        client_ip=client_ip,
    )
    return StockLocationResponse.model_validate(record)


@router.get(
    "",
    response_model=PaginatedResponse[StockLocationResponse],
    status_code=status.HTTP_200_OK,
    summary="List stock locations",
)
def list_stock_locations(
    manager: StockAdjusterDep,
    service: StockLocationServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    is_active: bool | None = Query(
        default=None,
        description="Filter by active or inactive status.",
    ),
) -> PaginatedResponse[StockLocationResponse]:
    """Return paginated shop stock locations (Manager only)."""
    records, total = service.list_locations(
        actor=manager,
        is_active=is_active,
        search=search,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[StockLocationResponse.model_validate(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/common",
    response_model=StockLocationResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve the common shop stock location",
)
def get_common_stock_location(
    manager: StockAdjusterDep,
    service: StockLocationServiceDep,
) -> StockLocationResponse:
    """Retrieve the single common SHOP stock location (Manager only)."""
    record = service.get_common_shop_location(actor=manager)
    return StockLocationResponse.model_validate(record)


@router.get(
    "/{stock_location_id}",
    response_model=StockLocationResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve stock location details",
)
def get_stock_location(
    stock_location_id: UUID,
    manager: StockAdjusterDep,
    service: StockLocationServiceDep,
) -> StockLocationResponse:
    """Retrieve a stock location by its UUID (Manager only)."""
    record = service.get_location(
        actor=manager,
        stock_location_id=stock_location_id,
    )
    return StockLocationResponse.model_validate(record)


@router.patch(
    "/{stock_location_id}",
    response_model=StockLocationResponse,
    status_code=status.HTTP_200_OK,
    summary="Update the common shop stock location",
)
def update_stock_location(
    stock_location_id: UUID,
    payload: UpdateStockLocationRequest,
    request: Request,
    settings: SettingsDep,
    manager: StockAdjusterDep,
    service: StockLocationServiceDep,
) -> StockLocationResponse:
    """Update the common shop stock location (Manager only; deactivation is disallowed)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    values = payload.model_dump(exclude_unset=True)
    record = service.update_location(
        actor=manager,
        stock_location_id=stock_location_id,
        values=values,
        client_ip=client_ip,
    )
    return StockLocationResponse.model_validate(record)
