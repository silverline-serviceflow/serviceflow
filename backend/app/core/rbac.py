"""Canonical staff roles, permission matrix, and standard role seeding helpers.

Silverline ServiceFlow is a staff-only portal with exactly three approved roles:
- MANAGER (display name: "Owner / Manager")
- TECHNICIAN
- FRONT_DESK
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.repositories.staff_users import RoleRecord, RoleRepository


class StaffRole(StrEnum):
    """The three approved internal staff roles for Silverline ServiceFlow."""

    MANAGER = "MANAGER"
    TECHNICIAN = "TECHNICIAN"
    FRONT_DESK = "FRONT_DESK"


@dataclass(frozen=True, slots=True)
class StandardRoleDefinition:
    """Metadata describing one of the three standard application roles."""

    role_name: StaffRole
    display_name: str
    description: str


STANDARD_ROLE_DEFINITIONS: tuple[StandardRoleDefinition, ...] = (
    StandardRoleDefinition(
        role_name=StaffRole.MANAGER,
        display_name="Owner / Manager",
        description=(
            "Overall operational control, staff user and role administration, "
            "technician assignment, parts approval and issuance, and management reports."
        ),
    ),
    StandardRoleDefinition(
        role_name=StaffRole.TECHNICIAN,
        display_name="Technician",
        description=(
            "Mobile repair and DTV/4G field technician access for assigned jobs, "
            "diagnosis, permitted status updates, parts requests, consumption, and returns."
        ),
    ),
    StandardRoleDefinition(
        role_name=StaffRole.FRONT_DESK,
        display_name="Front Desk Staff",
        description=(
            "Internal customer and device intake, service request registration, "
            "service coordination, and authorized service payment recording."
        ),
    ),
)

ROLE_DISPLAY_NAMES: dict[StaffRole, str] = {
    role_def.role_name: role_def.display_name for role_def in STANDARD_ROLE_DEFINITIONS
}

APPROVED_ROLE_NAMES: frozenset[str] = frozenset(role.value for role in StaffRole)


class Permission(StrEnum):
    """Granular server-side permissions mapped to the three approved staff roles."""

    # User & role administration (Manager-only)
    USERS_MANAGE = "users:manage"
    ROLES_ASSIGN = "roles:assign"
    AUDIT_VIEW = "audit:view"

    # Customer, device & service intake
    CUSTOMERS_MANAGE = "customers:manage"
    DEVICES_MANAGE = "devices:manage"
    SERVICE_REQUESTS_CREATE = "service_requests:create"
    SERVICE_REQUESTS_VIEW = "service_requests:view"

    # Service job management & assignment
    JOBS_CREATE = "jobs:create"
    JOBS_VIEW = "jobs:view"
    JOBS_ASSIGN = "jobs:assign"
    JOBS_STATUS_UPDATE_ALL = "jobs:status_update_all"
    JOBS_STATUS_UPDATE_ASSIGNED = "jobs:status_update_assigned"

    # Technician work execution
    ASSIGNED_WORK_VIEW = "assigned_work:view"
    DIAGNOSIS_RECORD = "diagnosis:record"
    DIAGNOSIS_VIEW = "diagnosis:view"
    VISIT_OUTCOME_RECORD = "visit_outcome:record"

    # Parts & inventory accountability (no separate Parts Controller role)
    PARTS_CATALOGUE_MANAGE = "parts_catalogue:manage"
    PARTS_REQUEST_CREATE = "parts_request:create"
    PARTS_APPROVE = "parts:approve"
    PARTS_ISSUE = "parts:issue"
    PARTS_CONSUMPTION_RECORD = "parts_consumption:record"
    PARTS_CONSUMPTION_VIEW = "parts_consumption:view"
    PARTS_RETURN_RECORD = "parts_return:record"
    PARTS_RETURN_VIEW = "parts_return:view"
    STOCK_ADJUST = "stock:adjust"

    # Payments & warranties
    PAYMENTS_RECORD = "payments:record"
    PAYMENTS_VIEW = "payments:view"
    WARRANTIES_MANAGE = "warranties:manage"

    # Dashboards & reporting
    DASHBOARD_MANAGER_VIEW = "dashboard:manager:view"
    DASHBOARD_TECHNICIAN_VIEW = "dashboard:technician:view"
    DASHBOARD_FRONT_DESK_VIEW = "dashboard:front_desk:view"
    REPORTS_MANAGEMENT_VIEW = "reports:management:view"
    REPORTS_OPERATIONAL_VIEW = "reports:operational:view"


ROLE_PERMISSIONS: dict[StaffRole, frozenset[Permission]] = {
    StaffRole.MANAGER: frozenset(
        {
            Permission.USERS_MANAGE,
            Permission.ROLES_ASSIGN,
            Permission.AUDIT_VIEW,
            Permission.CUSTOMERS_MANAGE,
            Permission.DEVICES_MANAGE,
            Permission.SERVICE_REQUESTS_CREATE,
            Permission.SERVICE_REQUESTS_VIEW,
            Permission.JOBS_CREATE,
            Permission.JOBS_VIEW,
            Permission.JOBS_ASSIGN,
            Permission.JOBS_STATUS_UPDATE_ALL,
            Permission.DIAGNOSIS_VIEW,
            Permission.PARTS_CATALOGUE_MANAGE,
            Permission.PARTS_REQUEST_CREATE,
            Permission.PARTS_APPROVE,
            Permission.PARTS_ISSUE,
            Permission.PARTS_CONSUMPTION_VIEW,
            Permission.PARTS_RETURN_VIEW,
            Permission.STOCK_ADJUST,
            Permission.PAYMENTS_RECORD,
            Permission.PAYMENTS_VIEW,
            Permission.WARRANTIES_MANAGE,
            Permission.DASHBOARD_MANAGER_VIEW,
            Permission.REPORTS_MANAGEMENT_VIEW,
            Permission.REPORTS_OPERATIONAL_VIEW,
        }
    ),
    StaffRole.TECHNICIAN: frozenset(
        {
            Permission.JOBS_VIEW,
            Permission.ASSIGNED_WORK_VIEW,
            Permission.DIAGNOSIS_RECORD,
            Permission.DIAGNOSIS_VIEW,
            Permission.JOBS_STATUS_UPDATE_ASSIGNED,
            Permission.VISIT_OUTCOME_RECORD,
            Permission.PARTS_REQUEST_CREATE,
            Permission.PARTS_CONSUMPTION_RECORD,
            Permission.PARTS_CONSUMPTION_VIEW,
            Permission.PARTS_RETURN_RECORD,
            Permission.PARTS_RETURN_VIEW,
            Permission.DASHBOARD_TECHNICIAN_VIEW,
        }
    ),
    StaffRole.FRONT_DESK: frozenset(
        {
            Permission.CUSTOMERS_MANAGE,
            Permission.DEVICES_MANAGE,
            Permission.SERVICE_REQUESTS_CREATE,
            Permission.SERVICE_REQUESTS_VIEW,
            Permission.JOBS_VIEW,
            Permission.PAYMENTS_RECORD,
            Permission.PAYMENTS_VIEW,
            Permission.WARRANTIES_MANAGE,
            Permission.DASHBOARD_FRONT_DESK_VIEW,
            Permission.REPORTS_OPERATIONAL_VIEW,
        }
    ),
}


def permissions_for_roles(roles: Iterable[StaffRole]) -> frozenset[Permission]:
    """Return the union of permissions granted by the supplied staff roles."""
    granted: set[Permission] = set()
    for role in roles:
        granted.update(ROLE_PERMISSIONS.get(role, frozenset()))
    return frozenset(granted)


def has_any_role(user_roles: Iterable[StaffRole], required_roles: Iterable[StaffRole]) -> bool:
    """Return True if the user holds at least one of the required roles."""
    user_role_set = set(user_roles)
    return any(role in user_role_set for role in required_roles)


def has_all_permissions(
    user_roles: Iterable[StaffRole],
    required_permissions: Iterable[Permission],
) -> bool:
    """Return True if the user's roles grant every required permission."""
    granted = permissions_for_roles(user_roles)
    return all(permission in granted for permission in required_permissions)


def seed_standard_roles(role_repo: "RoleRepository") -> list["RoleRecord"]:
    """Idempotently ensure the three standard staff roles exist in the role store."""
    seeded: list[RoleRecord] = []
    for role_def in STANDARD_ROLE_DEFINITIONS:
        seeded.append(
            role_repo.ensure_role(
                role_name=role_def.role_name,
                description=role_def.description,
            )
        )
    return seeded


def load_standard_roles(role_repo: "RoleRepository") -> dict[StaffRole, "RoleRecord"]:
    """Load and verify that all three approved roles are present in the role store."""
    roles = {record.role_name: record for record in role_repo.list_roles()}
    missing = [role for role in StaffRole if role not in roles]
    if missing:
        missing_names = ", ".join(role.value for role in missing)
        raise RuntimeError(f"Missing required standard roles: {missing_names}")
    return roles
