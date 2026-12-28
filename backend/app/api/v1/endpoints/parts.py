"""Parts catalogue management endpoints (/api/v1/parts/*)."""

from uuid import UUID

from fastapi import APIRouter, Query, status

from app.api.dependencies import PartsCatalogueManagerDep, PartsServiceDep
from app.api.query_params import PaginationDep, SearchQueryDep
from app.schemas.common import PaginatedResponse
from app.schemas.parts import CreatePartRequest, PartResponse, UpdatePartRequest

router = APIRouter(prefix="/parts", tags=["Parts Catalogue"])


@router.post(
    "",
    response_model=PartResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a catalogue part",
)
def create_part(
    payload: CreatePartRequest,
    _manager: PartsCatalogueManagerDep,
    service: PartsServiceDep,
) -> PartResponse:
    """Create a new part in the catalogue."""
    record = service.create_part(
        sku=payload.sku,
        part_name=payload.part_name,
        description=payload.description,
        unit_of_measure=payload.unit_of_measure,
        reorder_level=payload.reorder_level,
    )
    return PartResponse.model_validate(record.__dict__)


@router.get(
    "",
    response_model=PaginatedResponse[PartResponse],
    status_code=status.HTTP_200_OK,
    summary="List catalogue parts",
)
def list_parts(
    _manager: PartsCatalogueManagerDep,
    service: PartsServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    is_active: bool | None = Query(
        default=None,
        description="Filter by active or inactive status.",
    ),
) -> PaginatedResponse[PartResponse]:
    """Return a paginated parts catalogue with optional search and status filtering."""
    records, total = service.list_parts(
        search=search,
        is_active=is_active,
        page=pagination.page,
        page_size=pagination.page_size,
    )

    return PaginatedResponse.create(
        items=[PartResponse.model_validate(record.__dict__) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/{part_id}",
    response_model=PartResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve part details",
)
def get_part(
    part_id: UUID,
    _manager: PartsCatalogueManagerDep,
    service: PartsServiceDep,
) -> PartResponse:
    """Retrieve a catalogue part by its ID."""
    record = service.get_part(part_id)
    return PartResponse.model_validate(record.__dict__)


@router.patch(
    "/{part_id}",
    response_model=PartResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a catalogue part",
)
def update_part(
    part_id: UUID,
    payload: UpdatePartRequest,
    _manager: PartsCatalogueManagerDep,
    service: PartsServiceDep,
) -> PartResponse:
    """Update an existing catalogue part."""
    values = payload.model_dump(exclude_unset=True)

    record = service.update_part(
        part_id=part_id,
        values=values,
    )
    return PartResponse.model_validate(record.__dict__)
