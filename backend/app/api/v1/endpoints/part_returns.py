"""Technician unused and damaged parts return endpoints and role-scoped retrieval (M6-07)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import (
    PartReturnServiceDep,
    PartsReturnRecorderDep,
    PartsReturnViewerDep,
    SettingsDep,
)
from app.api.query_params import PaginationDep
from app.core.security import resolve_client_ip
from app.repositories.part_returns import PartReturnItemDraft
from app.schemas.common import PaginatedResponse
from app.schemas.part_returns import (
    CreatePartReturnRequest,
    PartIssueReturnableSummaryResponse,
    PartReturnItemCondition,
    PartReturnResponse,
)

router = APIRouter(prefix="/part-returns", tags=["Part Returns"])


@router.post(
    "",
    response_model=PartReturnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record unused, damaged, or defective parts returns",
)
def create_part_return(
    payload: CreatePartReturnRequest,
    request: Request,
    settings: SettingsDep,
    technician_user: PartsReturnRecorderDep,
    service: PartReturnServiceDep,
) -> PartReturnResponse:
    """Atomically return parts, restock GOOD items to SHOP, and log RETURN/DAMAGE movements."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    drafts = [
        PartReturnItemDraft(
            issue_item_id=item.issue_item_id,
            returned_quantity=item.returned_quantity,
            item_condition=item.item_condition,
            notes=item.notes,
        )
        for item in payload.items
    ]
    created = service.record_return(
        actor=technician_user,
        part_issue_id=payload.part_issue_id,
        items=drafts,
        received_by_user_id=payload.received_by_user_id,
        notes=payload.notes,
        reference_code=payload.reference_code,
        client_ip=client_ip,
    )
    return PartReturnResponse.model_validate(created)


@router.get(
    "",
    response_model=PaginatedResponse[PartReturnResponse],
    status_code=status.HTTP_200_OK,
    summary="List parts return history",
)
def list_part_returns(
    viewer: PartsReturnViewerDep,
    service: PartReturnServiceDep,
    pagination: PaginationDep,
    part_issue_id: UUID | None = Query(
        default=None,
        description="Optional filter by parent part issue batch ID.",
    ),
    issue_item_id: UUID | None = Query(
        default=None,
        description="Optional filter by issued part line item ID.",
    ),
    job_id: UUID | None = Query(
        default=None,
        description="Optional filter by service job ID.",
    ),
    technician_id: UUID | None = Query(
        default=None,
        description="Optional filter by returning technician ID (Managers may view any).",
    ),
    item_condition: PartReturnItemCondition | None = Query(
        default=None,
        description="Optional filter by returned item condition (GOOD, DAMAGED, DEFECTIVE).",
    ),
) -> PaginatedResponse[PartReturnResponse]:
    """Return paginated return history (own records for Technician; org-wide for Manager)."""
    records, total = service.list_returns(
        actor=viewer,
        part_issue_id=part_issue_id,
        issue_item_id=issue_item_id,
        job_id=job_id,
        technician_id=technician_id,
        item_condition=item_condition,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[PartReturnResponse.model_validate(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/issues/{part_issue_id}/returnable",
    response_model=PartIssueReturnableSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve returnable outstanding breakdown for a parts issue batch",
)
def get_part_issue_returnable_summary(
    part_issue_id: UUID,
    viewer: PartsReturnViewerDep,
    service: PartReturnServiceDep,
) -> PartIssueReturnableSummaryResponse:
    """Return issued, consumed, returned (by condition), and remaining quantities (role-scoped)."""
    summary = service.get_issue_returnable_summary(
        actor=viewer,
        part_issue_id=part_issue_id,
    )
    return PartIssueReturnableSummaryResponse.model_validate(summary)


@router.get(
    "/{part_return_id}",
    response_model=PartReturnResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve details for a specific parts return record",
)
def get_part_return(
    part_return_id: UUID,
    viewer: PartsReturnViewerDep,
    service: PartReturnServiceDep,
) -> PartReturnResponse:
    """Retrieve return header and item details (own for Technician; org-wide for Manager)."""
    record = service.get_return(
        actor=viewer,
        part_return_id=part_return_id,
    )
    return PartReturnResponse.model_validate(record)
