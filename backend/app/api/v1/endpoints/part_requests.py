"""Technician parts request creation and ownership-scoped retrieval endpoints (M6-03)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import (
    PartRequestServiceDep,
    SettingsDep,
    TechnicianPartsRequesterDep,
)
from app.api.query_params import PaginationDep
from app.core.security import resolve_client_ip
from app.repositories.part_requests import PartRequestItemDraft, PartRequestRecord
from app.schemas.common import PaginatedResponse
from app.schemas.part_requests import (
    CreatePartRequestRequest,
    PartRequestItemStatusSummary,
    PartRequestResponse,
    PartRequestStatus,
    PartRequestStatusResponse,
)

router = APIRouter(prefix="/part-requests", tags=["Part Requests"])


def _to_status_response(record: PartRequestRecord) -> PartRequestStatusResponse:
    return PartRequestStatusResponse(
        part_request_id=record.part_request_id,
        job_id=record.job_id,
        job_number=record.job_number,
        job_status=record.job_status,
        requested_by_technician_id=record.requested_by_technician_id,
        request_status=record.request_status,
        requested_at=record.requested_at,
        reviewed_by_user_id=record.reviewed_by_user_id,
        reviewed_at=record.reviewed_at,
        review_note=record.review_note,
        item_count=len(record.items),
        item_statuses=[
            PartRequestItemStatusSummary(
                request_item_id=item.request_item_id,
                part_id=item.part_id,
                sku=item.sku,
                requested_quantity=item.requested_quantity,
                approved_quantity=item.approved_quantity,
                item_status=item.item_status,
            )
            for item in record.items
        ],
    )


@router.post(
    "",
    response_model=PartRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a parts request for an assigned service job",
)
def create_part_request(
    payload: CreatePartRequestRequest,
    request: Request,
    settings: SettingsDep,
    technician_user: TechnicianPartsRequesterDep,
    service: PartRequestServiceDep,
) -> PartRequestResponse:
    """Create a PENDING parts request with one or more catalogue parts (Technician only)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    drafts = [
        PartRequestItemDraft(
            part_id=item.part_id,
            requested_quantity=item.requested_quantity,
            notes=item.notes,
        )
        for item in payload.items
    ]
    created = service.create_part_request(
        actor=technician_user,
        job_id=payload.job_id,
        items=drafts,
        client_ip=client_ip,
    )
    return PartRequestResponse.model_validate(created)


@router.get(
    "",
    response_model=PaginatedResponse[PartRequestResponse],
    status_code=status.HTTP_200_OK,
    summary="List the authenticated technician's own parts requests",
)
def list_own_part_requests(
    technician_user: TechnicianPartsRequesterDep,
    service: PartRequestServiceDep,
    pagination: PaginationDep,
    job_id: UUID | None = Query(
        default=None,
        description="Optional filter by service job ID (within caller's own requests).",
    ),
    request_status: PartRequestStatus | None = Query(
        default=None,
        description="Optional filter by part request status.",
    ),
) -> PaginatedResponse[PartRequestResponse]:
    """Return paginated parts requests submitted by the authenticated technician."""
    records, total = service.list_own_part_requests(
        actor=technician_user,
        job_id=job_id,
        request_status=request_status,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[PartRequestResponse.model_validate(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/{part_request_id}",
    response_model=PartRequestResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve details for one of the authenticated technician's parts requests",
)
def get_own_part_request(
    part_request_id: UUID,
    technician_user: TechnicianPartsRequesterDep,
    service: PartRequestServiceDep,
) -> PartRequestResponse:
    """Return full details and request items for a request owned by the authenticated technician."""
    record = service.get_own_part_request(
        actor=technician_user,
        part_request_id=part_request_id,
    )
    return PartRequestResponse.model_validate(record)


@router.get(
    "/{part_request_id}/status",
    response_model=PartRequestStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve status summary for one of the authenticated technician's parts requests",
)
def get_own_part_request_status(
    part_request_id: UUID,
    technician_user: TechnicianPartsRequesterDep,
    service: PartRequestServiceDep,
) -> PartRequestStatusResponse:
    """Return status and line-item approval progress for the caller's own parts request."""
    record = service.get_own_part_request(
        actor=technician_user,
        part_request_id=part_request_id,
    )
    return _to_status_response(record)
