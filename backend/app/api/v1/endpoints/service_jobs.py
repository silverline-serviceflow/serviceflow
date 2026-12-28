"""Staff-only job card and job status endpoints (M4-04, M4-06, M4-08)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import DbSessionDep, require_permissions, require_roles
from app.api.query_params import DateRangeDep, PaginationDep, PaginationParams, SearchQueryDep
from app.core.rbac import Permission, StaffRole, has_all_permissions
from app.models.service_job import JobStatus, ServiceJob
from app.models.service_request import ServiceCategory
from app.repositories.staff_users import StaffUserRecord
from app.schemas.common import PaginatedResponse
from app.schemas.service_job import (
    JobStatusHistoryResponse,
    JobStatusUpdate,
    ServiceJobCreate,
    ServiceJobResponse,
)
from app.services.service_job import ServiceJobService

router = APIRouter(tags=["Service jobs"])

# Technicians hold jobs:view for assigned jobs only. M5-06 gives them their own job list.
JOB_READERS = Depends(require_roles(StaffRole.MANAGER, StaffRole.FRONT_DESK))


def get_service_job_service(session: DbSessionDep) -> ServiceJobService:
    """Build the service job service for the current request."""
    return ServiceJobService(session)


ServiceJobServiceDep = Annotated[ServiceJobService, Depends(get_service_job_service)]
JobCreatorDep = Annotated[StaffUserRecord, Depends(require_permissions(Permission.JOBS_CREATE))]
JobStatusUpdaterDep = Annotated[
    StaffUserRecord, Depends(require_roles(StaffRole.MANAGER, StaffRole.TECHNICIAN))
]


def _to_page(
    result: tuple[list[ServiceJob], int], pagination: PaginationParams
) -> PaginatedResponse[ServiceJobResponse]:
    jobs, total = result
    return PaginatedResponse.create(
        items=[ServiceJobResponse.model_validate(job) for job in jobs],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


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
    "/service-requests/{request_id}/jobs",
    response_model=PaginatedResponse[ServiceJobResponse],
    dependencies=[JOB_READERS],
)
def list_request_jobs(
    request_id: UUID,
    service: ServiceJobServiceDep,
    pagination: PaginationDep,
) -> PaginatedResponse[ServiceJobResponse]:
    """List the jobs created from one request, newest first."""
    result = service.list_for_request(
        request_id, page=pagination.page, page_size=pagination.page_size
    )
    return _to_page(result, pagination)


@router.get(
    "/service-jobs",
    response_model=PaginatedResponse[ServiceJobResponse],
    dependencies=[JOB_READERS],
)
def list_service_jobs(
    service: ServiceJobServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    date_range: DateRangeDep,
    current_status: Annotated[JobStatus | None, Query()] = None,
    job_type: Annotated[ServiceCategory | None, Query()] = None,
    technician_id: Annotated[
        UUID | None, Query(description="Jobs with a current or completed assignment.")
    ] = None,
) -> PaginatedResponse[ServiceJobResponse]:
    """List jobs, newest first. Dates apply to when the job was received.

    Search by job or request number, customer name, code or phone, or device serial number/IMEI.
    """
    received_from, received_before = date_range.to_utc_bounds()
    result = service.search(
        query=search,
        status=current_status,
        job_type=job_type,
        technician_id=technician_id,
        received_from=received_from,
        received_before=received_before,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return _to_page(result, pagination)


@router.get("/service-jobs/{job_id}", response_model=ServiceJobResponse, dependencies=[JOB_READERS])
def get_service_job(job_id: UUID, service: ServiceJobServiceDep) -> ServiceJobResponse:
    """Return one job card."""
    return ServiceJobResponse.model_validate(service.get(job_id))


@router.patch("/service-jobs/{job_id}/status", response_model=ServiceJobResponse)
def change_job_status(
    job_id: UUID,
    data: JobStatusUpdate,
    user: JobStatusUpdaterDep,
    service: ServiceJobServiceDep,
) -> ServiceJobResponse:
    """Change a job's status. Technicians can only report progress on jobs assigned to them."""
    can_update_all = has_all_permissions(user.roles, [Permission.JOBS_STATUS_UPDATE_ALL])
    return ServiceJobResponse.model_validate(
        service.change_status(job_id, data, user.user_id, assigned_only=not can_update_all)
    )


@router.get(
    "/service-jobs/{job_id}/status-history",
    response_model=PaginatedResponse[JobStatusHistoryResponse],
    dependencies=[JOB_READERS],
)
def list_job_status_history(
    job_id: UUID, service: ServiceJobServiceDep, pagination: PaginationDep
) -> PaginatedResponse[JobStatusHistoryResponse]:
    """List a job's status changes, newest first."""
    entries, total = service.list_history(
        job_id, page=pagination.page, page_size=pagination.page_size
    )
    return PaginatedResponse.create(
        items=[JobStatusHistoryResponse.model_validate(entry) for entry in entries],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )
