"""Staff-only job card endpoints (M4-04)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.dependencies import DbSessionDep, require_permissions, require_roles
from app.api.query_params import PaginationDep
from app.core.rbac import Permission, StaffRole
from app.repositories.staff_users import StaffUserRecord
from app.schemas.common import PaginatedResponse
from app.schemas.service_job import ServiceJobCreate, ServiceJobResponse
from app.services.service_job import ServiceJobService

# Technicians hold jobs:view for assigned jobs only, so they stay out until M5 adds assignments.
router = APIRouter(
    tags=["Service jobs"],
    dependencies=[Depends(require_roles(StaffRole.MANAGER, StaffRole.FRONT_DESK))],
)


def get_service_job_service(session: DbSessionDep) -> ServiceJobService:
    """Build the service job service for the current request."""
    return ServiceJobService(session)


ServiceJobServiceDep = Annotated[ServiceJobService, Depends(get_service_job_service)]
JobCreatorDep = Annotated[StaffUserRecord, Depends(require_permissions(Permission.JOBS_CREATE))]


@router.post(
    "/service-requests/{request_id}/jobs",
    response_model=ServiceJobResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_service_job(
    request_id: UUID,
    data: ServiceJobCreate,
    user: JobCreatorDep,
    service: ServiceJobServiceDep,
) -> ServiceJobResponse:
    """Create a job card from a request and mark the request converted. Managers only."""
    return ServiceJobResponse.model_validate(service.create(request_id, data, user.user_id))


@router.get(
    "/service-requests/{request_id}/jobs", response_model=PaginatedResponse[ServiceJobResponse]
)
def list_request_jobs(
    request_id: UUID,
    service: ServiceJobServiceDep,
    pagination: PaginationDep,
) -> PaginatedResponse[ServiceJobResponse]:
    """List the jobs created from one request, newest first."""
    jobs, total = service.list_for_request(
        request_id, page=pagination.page, page_size=pagination.page_size
    )
    return PaginatedResponse.create(
        items=[ServiceJobResponse.model_validate(job) for job in jobs],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/service-jobs/{job_id}", response_model=ServiceJobResponse)
def get_service_job(job_id: UUID, service: ServiceJobServiceDep) -> ServiceJobResponse:
    """Return one job card."""
    return ServiceJobResponse.model_validate(service.get(job_id))
