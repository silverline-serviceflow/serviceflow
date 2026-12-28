"""Technician parts consumption recording and role-scoped retrieval endpoints (M6-06)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import (
    PartConsumptionServiceDep,
    PartsConsumptionRecorderDep,
    PartsConsumptionViewerDep,
    SettingsDep,
)
from app.api.query_params import PaginationDep
from app.core.security import resolve_client_ip
from app.schemas.common import PaginatedResponse
from app.schemas.part_consumptions import (
    CreatePartConsumptionRequest,
    IssueItemOutstandingResponse,
    PartConsumptionResponse,
)

router = APIRouter(prefix="/part-consumptions", tags=["Part Consumptions"])


@router.post(
    "",
    response_model=PartConsumptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record parts consumption against an issued part line",
)
def record_part_consumption(
    payload: CreatePartConsumptionRequest,
    request: Request,
    settings: SettingsDep,
    technician_user: PartsConsumptionRecorderDep,
    service: PartConsumptionServiceDep,
) -> PartConsumptionResponse:
    """Atomically record technician parts consumption and CONSUMPTION movement (Technician only)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    created = service.record_consumption(
        actor=technician_user,
        issue_item_id=payload.issue_item_id,
        consumed_quantity=payload.consumed_quantity,
        job_id=payload.job_id,
        notes=payload.notes,
        reference_code=payload.reference_code,
        client_ip=client_ip,
    )
    return PartConsumptionResponse.model_validate(created)


@router.get(
    "",
    response_model=PaginatedResponse[PartConsumptionResponse],
    status_code=status.HTTP_200_OK,
    summary="List parts consumption history",
)
def list_part_consumptions(
    viewer: PartsConsumptionViewerDep,
    service: PartConsumptionServiceDep,
    pagination: PaginationDep,
    issue_item_id: UUID | None = Query(
        default=None,
        description="Optional filter by issued part line item ID.",
    ),
    part_issue_id: UUID | None = Query(
        default=None,
        description="Optional filter by part issue batch ID.",
    ),
    job_id: UUID | None = Query(
        default=None,
        description="Optional filter by service job ID.",
    ),
    technician_id: UUID | None = Query(
        default=None,
        description="Optional filter by technician ID (Managers may view any technician).",
    ),
) -> PaginatedResponse[PartConsumptionResponse]:
    """Return paginated consumption history (own records for Technician; org-wide for Manager)."""
    records, total = service.list_consumptions(
        actor=viewer,
        issue_item_id=issue_item_id,
        part_issue_id=part_issue_id,
        job_id=job_id,
        technician_id=technician_id,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[PartConsumptionResponse.model_validate(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/issue-items/{issue_item_id}/outstanding",
    response_model=IssueItemOutstandingResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve outstanding issued quantity for an issue line item",
)
def get_issue_item_outstanding(
    issue_item_id: UUID,
    viewer: PartsConsumptionViewerDep,
    service: PartConsumptionServiceDep,
) -> IssueItemOutstandingResponse:
    """Return issued, consumed, returned, and remaining outstanding quantity (role-scoped)."""
    summary = service.get_issue_item_outstanding(
        actor=viewer,
        issue_item_id=issue_item_id,
    )
    return IssueItemOutstandingResponse.model_validate(summary)


@router.get(
    "/{consumption_id}",
    response_model=PartConsumptionResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve details for a specific parts consumption record",
)
def get_part_consumption(
    consumption_id: UUID,
    viewer: PartsConsumptionViewerDep,
    service: PartConsumptionServiceDep,
) -> PartConsumptionResponse:
    """Return consumption record detail (ownership-scoped for Technician; org-wide for Manager)."""
    record = service.get_consumption(
        actor=viewer,
        consumption_id=consumption_id,
    )
    return PartConsumptionResponse.model_validate(record)
