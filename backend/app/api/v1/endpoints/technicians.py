"""Manager-only technician profile management endpoints (/api/v1/technicians/*)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.dependencies import ManagerUserDep, SettingsDep, TechnicianServiceDep
from app.api.query_params import (
    PaginationDep,
    SearchQueryDep,
    SortParams,
    create_sort_dependency,
)
from app.core.security import resolve_client_ip
from app.repositories.technicians import EmploymentStatus
from app.schemas.common import PaginatedResponse, SortOrder
from app.schemas.technicians import (
    CreateTechnicianRequest,
    TechnicianResponse,
    UpdateTechnicianRequest,
)

router = APIRouter(prefix="/technicians", tags=["Technician Management"])

_technician_sort_dep = create_sort_dependency(
    allowed_fields=("employee_code", "employment_status", "joined_at", "full_name"),
    default_field="employee_code",
    default_order=SortOrder.ASC,
)


@router.post(
    "",
    response_model=TechnicianResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a technician profile linked to a staff account",
)
def create_technician(
    payload: CreateTechnicianRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: TechnicianServiceDep,
) -> TechnicianResponse:
    """Create a technician profile for an active staff user holding the TECHNICIAN role."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    created = service.create_technician(
        actor=manager,
        user_id=payload.user_id,
        employee_code=payload.employee_code,
        employment_status=payload.employment_status,
        joined_at=payload.joined_at,
        client_ip=client_ip,
    )
    return TechnicianResponse.from_record(created)


@router.get(
    "",
    response_model=PaginatedResponse[TechnicianResponse],
    status_code=status.HTTP_200_OK,
    summary="List technician profiles",
)
def list_technicians(
    _manager: ManagerUserDep,
    service: TechnicianServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    sort: SortParams = Depends(_technician_sort_dep),
    employment_status: EmploymentStatus | None = Query(
        default=None,
        description="Filter technicians by employment status.",
    ),
) -> PaginatedResponse[TechnicianResponse]:
    """Return a paginated, sorted, and filtered list of technician profiles."""
    records, total = service.list_technicians(
        page=pagination.page,
        page_size=pagination.page_size,
        sort_by=sort.sort_by,
        sort_order=sort.sort_order.value,
        employment_status=employment_status,
        search=search,
    )
    return PaginatedResponse.create(
        items=[TechnicianResponse.from_record(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/{technician_id}",
    response_model=TechnicianResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve technician profile details",
)
def get_technician(
    technician_id: UUID,
    _manager: ManagerUserDep,
    service: TechnicianServiceDep,
) -> TechnicianResponse:
    """Return details for a single technician profile."""
    record = service.get_technician(technician_id)
    return TechnicianResponse.from_record(record)


@router.patch(
    "/{technician_id}",
    response_model=TechnicianResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a technician profile",
)
def update_technician(
    technician_id: UUID,
    payload: UpdateTechnicianRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: TechnicianServiceDep,
) -> TechnicianResponse:
    """Update employee code, employment status, or joined date on a technician profile."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    fields = payload.model_fields_set
    updated = service.update_technician(
        actor=manager,
        technician_id=technician_id,
        update_employee_code="employee_code" in fields,
        employee_code=payload.employee_code,
        update_employment_status="employment_status" in fields,
        employment_status=payload.employment_status,
        update_joined_at="joined_at" in fields,
        joined_at=payload.joined_at,
        client_ip=client_ip,
    )
    return TechnicianResponse.from_record(updated)
