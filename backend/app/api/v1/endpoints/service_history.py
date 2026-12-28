"""Staff-only customer and device service history endpoints (M4-08)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends

from app.api.dependencies import DbSessionDep, require_roles
from app.api.query_params import PaginationDep, PaginationParams
from app.core.rbac import StaffRole
from app.schemas.common import PaginatedResponse
from app.schemas.service_history import ServiceHistoryEntry
from app.schemas.service_job import ServiceJobResponse
from app.schemas.service_request import ServiceRequestResponse
from app.services.service_history import History, ServiceHistoryService

router = APIRouter(
    tags=["Service history"],
    dependencies=[Depends(require_roles(StaffRole.MANAGER, StaffRole.FRONT_DESK))],
)


def get_service_history_service(session: DbSessionDep) -> ServiceHistoryService:
    """Build the service history service for the current request."""
    return ServiceHistoryService(session)


ServiceHistoryServiceDep = Annotated[ServiceHistoryService, Depends(get_service_history_service)]


def _to_page(
    result: tuple[History, int], pagination: PaginationParams
) -> PaginatedResponse[ServiceHistoryEntry]:
    history, total = result
    return PaginatedResponse.create(
        items=[
            ServiceHistoryEntry(
                request=ServiceRequestResponse.model_validate(request),
                jobs=[ServiceJobResponse.model_validate(job) for job in jobs],
            )
            for request, jobs in history
        ],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/customers/{customer_id}/service-history",
    response_model=PaginatedResponse[ServiceHistoryEntry],
)
def get_customer_service_history(
    customer_id: UUID, service: ServiceHistoryServiceDep, pagination: PaginationDep
) -> PaginatedResponse[ServiceHistoryEntry]:
    """List a customer's requests with their jobs, newest first."""
    result = service.for_customer(customer_id, page=pagination.page, page_size=pagination.page_size)
    return _to_page(result, pagination)


@router.get(
    "/devices/{device_id}/service-history",
    response_model=PaginatedResponse[ServiceHistoryEntry],
)
def get_device_service_history(
    device_id: UUID, service: ServiceHistoryServiceDep, pagination: PaginationDep
) -> PaginatedResponse[ServiceHistoryEntry]:
    """List a device's requests with their jobs, newest first."""
    result = service.for_device(device_id, page=pagination.page, page_size=pagination.page_size)
    return _to_page(result, pagination)
