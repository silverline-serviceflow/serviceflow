"""Manager-authorized parts issuing endpoints from the common SHOP stock location (M6-05)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import (
    PartIssueServiceDep,
    PartsIssuerDep,
    SettingsDep,
)
from app.api.query_params import PaginationDep
from app.core.security import resolve_client_ip
from app.repositories.part_issues import PartIssueItemDraft
from app.schemas.common import PaginatedResponse
from app.schemas.part_issues import (
    CreatePartIssueRequest,
    PartIssueResponse,
    PartRequestIssuanceSummaryResponse,
)

router = APIRouter(prefix="/part-issues", tags=["Part Issues"])


@router.post(
    "",
    response_model=PartIssueResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue approved parts from common SHOP stock",
)
def create_part_issue(
    payload: CreatePartIssueRequest,
    request: Request,
    settings: SettingsDep,
    manager: PartsIssuerDep,
    service: PartIssueServiceDep,
) -> PartIssueResponse:
    """Atomically issue approved parts, deduct SHOP balance, and log ISSUE movements."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    drafts = [
        PartIssueItemDraft(
            request_item_id=item.request_item_id,
            issued_quantity=item.issued_quantity,
        )
        for item in payload.items
    ]
    created = service.issue_parts(
        actor=manager,
        part_request_id=payload.part_request_id,
        items=drafts,
        notes=payload.notes,
        reference_code=payload.reference_code,
        client_ip=client_ip,
    )
    return PartIssueResponse.model_validate(created)


@router.get(
    "",
    response_model=PaginatedResponse[PartIssueResponse],
    status_code=status.HTTP_200_OK,
    summary="List parts issue history",
)
def list_part_issues(
    manager: PartsIssuerDep,
    service: PartIssueServiceDep,
    pagination: PaginationDep,
    part_request_id: UUID | None = Query(
        default=None,
        description="Optional filter by originating part request ID.",
    ),
    job_id: UUID | None = Query(
        default=None,
        description="Optional filter by service job ID.",
    ),
    technician_id: UUID | None = Query(
        default=None,
        description="Optional filter by receiving technician ID.",
    ),
) -> PaginatedResponse[PartIssueResponse]:
    """Return paginated part issue batches with job, technician, and item details (Manager only)."""
    records, total = service.list_part_issues(
        actor=manager,
        part_request_id=part_request_id,
        job_id=job_id,
        technician_id=technician_id,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[PartIssueResponse.model_validate(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/requests/{part_request_id}/summary",
    response_model=PartRequestIssuanceSummaryResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve approved vs issued summary for a parts request",
)
def get_part_request_issuance_summary(
    part_request_id: UUID,
    manager: PartsIssuerDep,
    service: PartIssueServiceDep,
) -> PartRequestIssuanceSummaryResponse:
    """Return approved, total issued, and remaining approved quantities per item (Manager only)."""
    summary = service.get_request_issuance_summary(
        actor=manager,
        part_request_id=part_request_id,
    )
    return PartRequestIssuanceSummaryResponse.model_validate(summary)


@router.get(
    "/{part_issue_id}",
    response_model=PartIssueResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve details for a specific parts issue batch",
)
def get_part_issue(
    part_issue_id: UUID,
    manager: PartsIssuerDep,
    service: PartIssueServiceDep,
) -> PartIssueResponse:
    """Return full header and line-item details for a parts issue batch (Manager only)."""
    record = service.get_part_issue(
        actor=manager,
        part_issue_id=part_issue_id,
    )
    return PartIssueResponse.model_validate(record)
