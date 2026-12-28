"""Staff-only service request intake and lookup endpoints (M4-03)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import DbSessionDep, ServiceIntakeDep, require_permissions, require_roles
from app.api.query_params import DateRangeDep, PaginationDep, PaginationParams, SearchQueryDep
from app.core.rbac import Permission, StaffRole
from app.models.service_request import RequestStatus, ServiceCategory, ServiceRequest
from app.schemas.common import PaginatedResponse
from app.schemas.fields import SafeText
from app.schemas.service_request import (
    ServiceRequestCreate,
    ServiceRequestResponse,
    ServiceRequestReview,
    ServiceRequestStatusResponse,
)
from app.services.service_request import ServiceRequestService

router = APIRouter(
    tags=["Service requests"],
    dependencies=[Depends(require_permissions(Permission.SERVICE_REQUESTS_VIEW))],
)


def get_service_request_service(session: DbSessionDep) -> ServiceRequestService:
    """Build the service request service for the current request."""
    return ServiceRequestService(session)


ServiceRequestServiceDep = Annotated[ServiceRequestService, Depends(get_service_request_service)]


def _to_page(
    result: tuple[list[ServiceRequest], int], pagination: PaginationParams
) -> PaginatedResponse[ServiceRequestResponse]:
    requests, total = result
    return PaginatedResponse.create(
        items=[ServiceRequestResponse.model_validate(request) for request in requests],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post(
    "/service-requests",
    response_model=ServiceRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_service_request(
    data: ServiceRequestCreate, user: ServiceIntakeDep, service: ServiceRequestServiceDep
) -> ServiceRequestResponse:
    """Record a customer's service request under the signed-in staff member."""
    return ServiceRequestResponse.model_validate(service.create(data, user.user_id))


@router.get("/service-requests", response_model=PaginatedResponse[ServiceRequestResponse])
def list_service_requests(
    service: ServiceRequestServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    date_range: DateRangeDep,
    request_status: Annotated[RequestStatus | None, Query()] = None,
    service_category: Annotated[ServiceCategory | None, Query()] = None,
    request_number: Annotated[
        SafeText | None, Query(max_length=30, description="Complete request number.")
    ] = None,
) -> PaginatedResponse[ServiceRequestResponse]:
    """List service requests, newest first.

    Search by request number, customer name, code or phone, or device serial number/IMEI.
    """
    requested_from, requested_before = date_range.to_utc_bounds()
    result = service.search(
        query=search,
        category=service_category,
        requested_from=requested_from,
        requested_before=requested_before,
        request_status=request_status,
        request_number=request_number.strip().upper() if request_number else None,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return _to_page(result, pagination)


@router.get("/service-requests/{request_id}", response_model=ServiceRequestResponse)
def get_service_request(
    request_id: UUID, service: ServiceRequestServiceDep
) -> ServiceRequestResponse:
    """Return one service request."""
    return ServiceRequestResponse.model_validate(service.get(request_id))


@router.get("/service-requests/{request_id}/status", response_model=ServiceRequestStatusResponse)
def get_service_request_status(
    request_id: UUID, service: ServiceRequestServiceDep
) -> ServiceRequestStatusResponse:
    """Return only a service request's current status."""
    return ServiceRequestStatusResponse.model_validate(service.get(request_id))


@router.patch(
    "/service-requests/{request_id}/status",
    response_model=ServiceRequestStatusResponse,
    dependencies=[Depends(require_roles(StaffRole.MANAGER))],
)
def review_service_request(
    request_id: UUID, data: ServiceRequestReview, service: ServiceRequestServiceDep
) -> ServiceRequestStatusResponse:
    """Mark a request under review, rejected or cancelled. Managers only."""
    return ServiceRequestStatusResponse.model_validate(
        service.review(request_id, data.request_status)
    )


@router.get(
    "/customers/{customer_id}/service-requests",
    response_model=PaginatedResponse[ServiceRequestResponse],
)
def list_customer_service_requests(
    customer_id: UUID,
    service: ServiceRequestServiceDep,
    pagination: PaginationDep,
) -> PaginatedResponse[ServiceRequestResponse]:
    """List one customer's service requests, newest first."""
    result = service.list_for_customer(
        customer_id, page=pagination.page, page_size=pagination.page_size
    )
    return _to_page(result, pagination)
