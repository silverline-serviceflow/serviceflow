"""Manager-only internal staff user and role administration endpoints (/api/v1/users/*)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.dependencies import SettingsDep, StaffUserAdminServiceDep, UserAdminDep
from app.api.query_params import (
    PaginationDep,
    SearchQueryDep,
    SortParams,
    create_sort_dependency,
)
from app.core.rbac import StaffRole
from app.core.security import resolve_client_ip
from app.schemas.auth import StaffUserSummary
from app.schemas.common import PaginatedResponse, SortOrder
from app.schemas.users import (
    CreateStaffUserRequest,
    RoleSummary,
    UpdateStaffRolesRequest,
    UpdateStaffStatusRequest,
)

router = APIRouter(prefix="/users", tags=["User Administration"])

_user_sort_dep = create_sort_dependency(
    allowed_fields=("created_at", "username", "email", "full_name", "last_login_at"),
    default_field="created_at",
    default_order=SortOrder.DESC,
)


@router.get(
    "/roles",
    response_model=list[RoleSummary],
    status_code=status.HTTP_200_OK,
    summary="List the three approved application roles",
)
def list_standard_roles(
    _admin: UserAdminDep,
    service: StaffUserAdminServiceDep,
) -> list[RoleSummary]:
    """Return the three approved roles available for staff role assignment."""
    return [RoleSummary.from_record(role) for role in service.list_available_roles()]


@router.post(
    "",
    response_model=StaffUserSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Create an internal staff user account",
)
def create_staff_user(
    payload: CreateStaffUserRequest,
    request: Request,
    settings: SettingsDep,
    admin: UserAdminDep,
    service: StaffUserAdminServiceDep,
) -> StaffUserSummary:
    """Create a new internal staff account with validated approved roles (MANAGER only)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    created = service.create_staff_user(
        actor=admin,
        full_name=payload.full_name,
        email=payload.email,
        username=payload.username,
        password=payload.password,
        phone=payload.phone,
        roles=payload.roles,
        is_active=payload.is_active,
        client_ip=client_ip,
    )
    return StaffUserSummary.from_record(created)


@router.get(
    "",
    response_model=PaginatedResponse[StaffUserSummary],
    status_code=status.HTTP_200_OK,
    summary="List internal staff accounts",
)
def list_staff_users(
    _admin: UserAdminDep,
    service: StaffUserAdminServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    sort: SortParams = Depends(_user_sort_dep),
    is_active: bool | None = Query(default=None, description="Filter by account active status."),
    role: StaffRole | None = Query(default=None, description="Filter by assigned staff role."),
) -> PaginatedResponse[StaffUserSummary]:
    """Return a paginated, sorted, and filtered list of internal staff accounts."""
    records, total = service.list_staff_users(
        page=pagination.page,
        page_size=pagination.page_size,
        sort_by=sort.sort_by,
        sort_order=sort.sort_order.value,
        is_active=is_active,
        role=role,
        search=search,
    )
    return PaginatedResponse.create(
        items=[StaffUserSummary.from_record(record) for record in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/{user_id}",
    response_model=StaffUserSummary,
    status_code=status.HTTP_200_OK,
    summary="Retrieve internal staff user details",
)
def get_staff_user(
    user_id: UUID,
    _admin: UserAdminDep,
    service: StaffUserAdminServiceDep,
) -> StaffUserSummary:
    """Return details for a single internal staff account."""
    record = service.get_staff_user(user_id)
    return StaffUserSummary.from_record(record)


@router.patch(
    "/{user_id}/status",
    response_model=StaffUserSummary,
    status_code=status.HTTP_200_OK,
    summary="Activate or deactivate a staff account",
)
def update_staff_account_status(
    user_id: UUID,
    payload: UpdateStaffStatusRequest,
    request: Request,
    settings: SettingsDep,
    admin: UserAdminDep,
    service: StaffUserAdminServiceDep,
) -> StaffUserSummary:
    """Enable or disable a staff account (deactivation immediately revokes active tokens)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    updated = service.update_account_status(
        actor=admin,
        target_user_id=user_id,
        is_active=payload.is_active,
        client_ip=client_ip,
    )
    return StaffUserSummary.from_record(updated)


@router.put(
    "/{user_id}/roles",
    response_model=StaffUserSummary,
    status_code=status.HTTP_200_OK,
    summary="Assign approved roles to a staff account",
)
def update_staff_user_roles(
    user_id: UUID,
    payload: UpdateStaffRolesRequest,
    request: Request,
    settings: SettingsDep,
    admin: UserAdminDep,
    service: StaffUserAdminServiceDep,
) -> StaffUserSummary:
    """Replace the assigned roles of a staff account using the three approved roles only."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    updated = service.update_user_roles(
        actor=admin,
        target_user_id=user_id,
        roles=payload.roles,
        client_ip=client_ip,
    )
    return StaffUserSummary.from_record(updated)
