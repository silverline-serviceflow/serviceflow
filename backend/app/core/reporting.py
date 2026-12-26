"""Role-based data visibility foundations for dashboards and reporting (M3-07 / KAN-185).

Provides reusable scope enforcement without defining placeholder endpoints or inventing
unapproved business metrics while M1-09 views and M4/M5/M6 modules are pending.
"""

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from app.core.exceptions import ForbiddenError
from app.core.rbac import Permission, StaffRole, has_all_permissions
from app.repositories.staff_users import StaffUserRecord


class DashboardScope(StrEnum):
    """Supported role-scoped dashboard visibility profiles."""

    MANAGER = "MANAGER"
    TECHNICIAN = "TECHNICIAN"
    FRONT_DESK = "FRONT_DESK"


_SCOPE_REQUIRED_PERMISSION: dict[DashboardScope, Permission] = {
    DashboardScope.MANAGER: Permission.DASHBOARD_MANAGER_VIEW,
    DashboardScope.TECHNICIAN: Permission.DASHBOARD_TECHNICIAN_VIEW,
    DashboardScope.FRONT_DESK: Permission.DASHBOARD_FRONT_DESK_VIEW,
}


@dataclass(frozen=True, slots=True)
class VisibilityContext:
    """Resolved server-side data visibility boundary for a dashboard or report query."""

    actor_user_id: UUID
    scope: DashboardScope
    roles: tuple[StaffRole, ...]
    restricted_to_user_id: UUID | None


def resolve_dashboard_visibility(
    user: StaffUserRecord,
    requested_scope: DashboardScope,
) -> VisibilityContext:
    """Verify the staff user may access the requested dashboard scope and return its boundary."""
    required_permission = _SCOPE_REQUIRED_PERMISSION[requested_scope]
    if not has_all_permissions(user.roles, (required_permission,)):
        raise ForbiddenError(
            "You do not have permission to view this dashboard scope.",
            code="DASHBOARD_SCOPE_FORBIDDEN",
        )

    restricted_user_id = user.user_id if requested_scope is DashboardScope.TECHNICIAN else None
    return VisibilityContext(
        actor_user_id=user.user_id,
        scope=requested_scope,
        roles=user.roles,
        restricted_to_user_id=restricted_user_id,
    )


def enforce_technician_data_scope(
    visibility: VisibilityContext,
    target_user_id: UUID,
) -> None:
    """Ensure a technician-scoped visibility context cannot access another technician's records."""
    if (
        visibility.restricted_to_user_id is not None
        and visibility.restricted_to_user_id != target_user_id
    ):
        raise ForbiddenError(
            "Technicians may only access data associated with their own assigned work.",
            code="CROSS_TECHNICIAN_ACCESS_FORBIDDEN",
        )
