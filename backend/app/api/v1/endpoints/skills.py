"""Manager-only skill catalogue and technician-skill endpoints (/api/v1/skills, etc.)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status

from app.api.dependencies import ManagerUserDep, SettingsDep, SkillServiceDep
from app.api.query_params import (
    PaginationDep,
    SearchQueryDep,
    SortParams,
    create_sort_dependency,
)
from app.core.security import resolve_client_ip
from app.schemas.common import PaginatedResponse, SortOrder
from app.schemas.skills import (
    AssignTechnicianSkillRequest,
    CreateSkillRequest,
    SkillResponse,
    TechnicianSkillResponse,
    UpdateSkillRequest,
    UpdateTechnicianSkillRequest,
)
from app.schemas.technicians import TechnicianResponse

router = APIRouter(tags=["Technician Skills"])

_skill_sort_dep = create_sort_dependency(
    allowed_fields=("skill_name",),
    default_field="skill_name",
    default_order=SortOrder.ASC,
)


def _client_ip(request: Request, settings: SettingsDep) -> str | None:
    return resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )


@router.post(
    "/skills",
    response_model=SkillResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a skill in the reusable skill catalogue",
)
def create_skill(
    payload: CreateSkillRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: SkillServiceDep,
) -> SkillResponse:
    created = service.create_skill(
        actor=manager,
        skill_name=payload.skill_name,
        description=payload.description,
        client_ip=_client_ip(request, settings),
    )
    return SkillResponse.from_record(created)


@router.get(
    "/skills",
    response_model=PaginatedResponse[SkillResponse],
    status_code=status.HTTP_200_OK,
    summary="List skills in the catalogue",
)
def list_skills(
    _manager: ManagerUserDep,
    service: SkillServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    sort: SortParams = Depends(_skill_sort_dep),
) -> PaginatedResponse[SkillResponse]:
    records, total = service.list_skills(
        page=pagination.page,
        page_size=pagination.page_size,
        sort_by=sort.sort_by,
        sort_order=sort.sort_order.value,
        search=search,
    )
    return PaginatedResponse.create(
        items=[SkillResponse.from_record(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/skills/{skill_id}",
    response_model=SkillResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve skill catalogue details",
)
def get_skill(
    skill_id: UUID,
    _manager: ManagerUserDep,
    service: SkillServiceDep,
) -> SkillResponse:
    return SkillResponse.from_record(service.get_skill(skill_id))


@router.patch(
    "/skills/{skill_id}",
    response_model=SkillResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a skill catalogue entry",
)
def update_skill(
    skill_id: UUID,
    payload: UpdateSkillRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: SkillServiceDep,
) -> SkillResponse:
    fields = payload.model_fields_set
    updated = service.update_skill(
        actor=manager,
        skill_id=skill_id,
        update_skill_name="skill_name" in fields,
        skill_name=payload.skill_name,
        update_description="description" in fields,
        description=payload.description,
        client_ip=_client_ip(request, settings),
    )
    return SkillResponse.from_record(updated)


@router.get(
    "/skills/{skill_id}/technicians",
    response_model=list[TechnicianResponse],
    status_code=status.HTTP_200_OK,
    summary="List technicians holding a specific skill",
)
def list_technicians_by_skill(
    skill_id: UUID,
    _manager: ManagerUserDep,
    service: SkillServiceDep,
    active_only: bool = Query(
        default=True,
        description="When true, return only ACTIVE technicians suitable for new assignments.",
    ),
) -> list[TechnicianResponse]:
    records = service.list_technicians_by_skill(skill_id, active_only=active_only)
    return [TechnicianResponse.from_record(record) for record in records]


@router.post(
    "/technicians/{technician_id}/skills",
    response_model=TechnicianSkillResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a skill to a technician profile",
)
def assign_technician_skill(
    technician_id: UUID,
    payload: AssignTechnicianSkillRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: SkillServiceDep,
) -> TechnicianSkillResponse:
    record = service.assign_skill_to_technician(
        actor=manager,
        technician_id=technician_id,
        skill_id=payload.skill_id,
        proficiency_level=payload.proficiency_level,
        client_ip=_client_ip(request, settings),
    )
    return TechnicianSkillResponse.from_record(record)


@router.get(
    "/technicians/{technician_id}/skills",
    response_model=list[TechnicianSkillResponse],
    status_code=status.HTTP_200_OK,
    summary="List all skills assigned to a technician",
)
def list_technician_skills(
    technician_id: UUID,
    _manager: ManagerUserDep,
    service: SkillServiceDep,
) -> list[TechnicianSkillResponse]:
    records = service.list_technician_skills(technician_id)
    return [TechnicianSkillResponse.from_record(record) for record in records]


@router.patch(
    "/technicians/{technician_id}/skills/{skill_id}",
    response_model=TechnicianSkillResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a technician's proficiency level for a skill",
)
def update_technician_skill(
    technician_id: UUID,
    skill_id: UUID,
    payload: UpdateTechnicianSkillRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: SkillServiceDep,
) -> TechnicianSkillResponse:
    record = service.update_technician_skill(
        actor=manager,
        technician_id=technician_id,
        skill_id=skill_id,
        proficiency_level=payload.proficiency_level,
        client_ip=_client_ip(request, settings),
    )
    return TechnicianSkillResponse.from_record(record)


@router.delete(
    "/technicians/{technician_id}/skills/{skill_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a skill association from a technician",
)
def remove_technician_skill(
    technician_id: UUID,
    skill_id: UUID,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: SkillServiceDep,
) -> Response:
    service.remove_technician_skill(
        actor=manager,
        technician_id=technician_id,
        skill_id=skill_id,
        client_ip=_client_ip(request, settings),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
