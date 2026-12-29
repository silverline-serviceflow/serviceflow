"""Reusable FastAPI dependencies for routes (DB session, authentication, and RBAC)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.rbac import (
    Permission,
    StaffRole,
    has_all_permissions,
    has_any_role,
)
from app.core.reporting import (
    DashboardScope,
    VisibilityContext,
    resolve_dashboard_visibility,
)
from app.core.security import (
    AccessTokenClaims,
    FailedLoginTracker,
    LoginRateLimiter,
    TokenRevocationStore,
    UnconfiguredFailedLoginTracker,
    UnconfiguredTokenRevocationStore,
    get_failed_login_tracker,
    get_login_rate_limiter,
    get_token_revocation_store,
)
from app.db.session import get_db_session
from app.repositories.appointments import (
    AppointmentRepository,
    JobLookupGateway,
    SqlAlchemyAppointmentRepository,
    SqlAlchemyJobLookupGateway,
)
from app.repositories.assigned_work import (
    AssignedWorkRepository,
    SqlAlchemyAssignedWorkRepository,
)
from app.repositories.assignments import (
    AssignmentRepository,
    JobWorkflowGateway,
    SqlAlchemyAssignmentRepository,
    SqlAlchemyJobWorkflowGateway,
)
from app.repositories.availability import (
    AvailabilityRepository,
    SqlAlchemyAvailabilityRepository,
)
from app.repositories.inventory_reports import SqlAlchemyInventoryReportsRepository
from app.repositories.part_consumptions import SqlAlchemyPartConsumptionRepository
from app.repositories.part_issues import SqlAlchemyPartIssueRepository
from app.repositories.part_requests import SqlAlchemyPartRequestRepository
from app.repositories.part_returns import SqlAlchemyPartReturnRepository
from app.repositories.parts import SqlAlchemyPartRepository
from app.repositories.parts_reconciliation import SqlAlchemyPartsReconciliationRepository
from app.repositories.payments import (
    PaymentJobGateway,
    PaymentRepository,
    SqlAlchemyPaymentJobGateway,
    SqlAlchemyPaymentRepository,
)
from app.repositories.skills import SkillRepository, SqlAlchemySkillRepository
from app.repositories.sqlalchemy_security import (
    SqlAlchemyAuditLogRepository,
    SqlAlchemyRoleRepository,
    SqlAlchemyStaffUserRepository,
)
from app.repositories.staff_users import (
    AuditLogRepository,
    RoleRepository,
    StaffUserRecord,
    StaffUserRepository,
)
from app.repositories.stock import (
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
)
from app.repositories.technicians import (
    SqlAlchemyTechnicianRepository,
    TechnicianRepository,
)
from app.repositories.warranties import (
    SqlAlchemyWarrantyRepository,
    SqlAlchemyWarrantyTargetGateway,
    WarrantyRepository,
    WarrantyTargetGateway,
)
from app.services.appointments import AppointmentService
from app.services.assigned_work import AssignedWorkService
from app.services.assignments import AssignmentService
from app.services.auth import AuthService
from app.services.availability import AvailabilityService
from app.services.dashboards import DashboardService, MockDashboardDataProvider
from app.services.inventory_reports import InventoryReportsService
from app.services.part_consumptions import PartConsumptionService
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
from app.services.part_returns import PartReturnService
from app.services.parts import PartsService
from app.services.parts_reconciliation import PartsReconciliationService
from app.services.payments import PaymentService
from app.services.skills import SkillService
from app.services.stock import StockBalanceService, StockLocationService
from app.services.technicians import TechnicianService
from app.services.users import StaffUserAdminService
from app.services.warranties import WarrantyService

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbSessionDep = Annotated[Session, Depends(get_db_session)]

_bearer_scheme = HTTPBearer(
    scheme_name="StaffBearerAuth",
    description="Signed JWT access token returned by POST /api/v1/auth/login.",
    auto_error=False,
)


def get_staff_user_repository(db: DbSessionDep) -> StaffUserRepository:
    """Return the PostgreSQL SQLAlchemy staff user repository bound to the request session."""
    return SqlAlchemyStaffUserRepository(db)


def get_part_repository(db: DbSessionDep) -> SqlAlchemyPartRepository:
    """Return the SQLAlchemy parts repository bound to the request session."""
    return SqlAlchemyPartRepository(db)


PartRepoDep = Annotated[
    SqlAlchemyPartRepository,
    Depends(get_part_repository),
]


def get_stock_location_repository(db: DbSessionDep) -> SqlAlchemyStockLocationRepository:
    """Return the SQLAlchemy stock location repository bound to the request session."""
    return SqlAlchemyStockLocationRepository(db)


StockLocationRepoDep = Annotated[
    SqlAlchemyStockLocationRepository,
    Depends(get_stock_location_repository),
]


def get_stock_balance_repository(db: DbSessionDep) -> SqlAlchemyStockBalanceRepository:
    """Return the SQLAlchemy stock balance repository bound to the request session."""
    return SqlAlchemyStockBalanceRepository(db)


StockBalanceRepoDep = Annotated[
    SqlAlchemyStockBalanceRepository,
    Depends(get_stock_balance_repository),
]


def get_part_request_repository(db: DbSessionDep) -> SqlAlchemyPartRequestRepository:
    """Return the SQLAlchemy parts request repository bound to the request session."""
    return SqlAlchemyPartRequestRepository(db)


PartRequestRepoDep = Annotated[
    SqlAlchemyPartRequestRepository,
    Depends(get_part_request_repository),
]


def get_part_issue_repository(db: DbSessionDep) -> SqlAlchemyPartIssueRepository:
    """Return the SQLAlchemy parts issue repository bound to the request session."""
    return SqlAlchemyPartIssueRepository(db)


PartIssueRepoDep = Annotated[
    SqlAlchemyPartIssueRepository,
    Depends(get_part_issue_repository),
]


def get_part_consumption_repository(db: DbSessionDep) -> SqlAlchemyPartConsumptionRepository:
    """Return the SQLAlchemy parts consumption repository bound to the request session."""
    return SqlAlchemyPartConsumptionRepository(db)


PartConsumptionRepoDep = Annotated[
    SqlAlchemyPartConsumptionRepository,
    Depends(get_part_consumption_repository),
]


def get_part_return_repository(db: DbSessionDep) -> SqlAlchemyPartReturnRepository:
    """Return the SQLAlchemy parts return repository bound to the request session."""
    return SqlAlchemyPartReturnRepository(db)


PartReturnRepoDep = Annotated[
    SqlAlchemyPartReturnRepository,
    Depends(get_part_return_repository),
]


def get_parts_reconciliation_repository(
    db: DbSessionDep,
) -> SqlAlchemyPartsReconciliationRepository:
    """Return the SQLAlchemy parts reconciliation repository bound to the request session."""
    return SqlAlchemyPartsReconciliationRepository(db)


PartsReconciliationRepoDep = Annotated[
    SqlAlchemyPartsReconciliationRepository,
    Depends(get_parts_reconciliation_repository),
]


def get_inventory_reports_repository(
    db: DbSessionDep,
) -> SqlAlchemyInventoryReportsRepository:
    """Return the read-only SQLAlchemy inventory reports repository."""
    return SqlAlchemyInventoryReportsRepository(db)


InventoryReportsRepoDep = Annotated[
    SqlAlchemyInventoryReportsRepository,
    Depends(get_inventory_reports_repository),
]


def get_role_repository(db: DbSessionDep) -> RoleRepository:
    """Return the PostgreSQL SQLAlchemy role catalog repository bound to the request session."""
    return SqlAlchemyRoleRepository(db)


def get_audit_log_repository(db: DbSessionDep) -> AuditLogRepository:
    """Return the PostgreSQL SQLAlchemy append-only audit log repository."""
    return SqlAlchemyAuditLogRepository(db)


def get_technician_repository(db: DbSessionDep) -> TechnicianRepository:
    """Return the PostgreSQL SQLAlchemy technician repository bound to the request session."""
    return SqlAlchemyTechnicianRepository(db)


def get_skill_repository(db: DbSessionDep) -> SkillRepository:
    """Return the PostgreSQL SQLAlchemy skill repository bound to the request session."""
    return SqlAlchemySkillRepository(db)


def get_availability_repository(db: DbSessionDep) -> AvailabilityRepository:
    """Return the PostgreSQL SQLAlchemy availability repository bound to the request session."""
    return SqlAlchemyAvailabilityRepository(db)


def get_appointment_repository(db: DbSessionDep) -> AppointmentRepository:
    """Return the PostgreSQL SQLAlchemy appointment repository bound to the request session."""
    return SqlAlchemyAppointmentRepository(db)


def get_job_lookup_gateway(db: DbSessionDep) -> JobLookupGateway:
    """Return the PostgreSQL read-only JobLookupGateway bound to `service_job`."""
    return SqlAlchemyJobLookupGateway(db)


def get_assignment_repository(db: DbSessionDep) -> AssignmentRepository:
    """Return the PostgreSQL SQLAlchemy assignment repository bound to the request session."""
    return SqlAlchemyAssignmentRepository(db)


def get_job_workflow_gateway(db: DbSessionDep) -> JobWorkflowGateway:
    """Return the PostgreSQL JobWorkflowGateway backed by ServiceJobService."""
    return SqlAlchemyJobWorkflowGateway(db)


def get_assigned_work_repository(db: DbSessionDep) -> AssignedWorkRepository:
    """Return the PostgreSQL SQLAlchemy assigned-work repository bound to the request session."""
    return SqlAlchemyAssignedWorkRepository(db)


def get_payment_repository(db: DbSessionDep) -> PaymentRepository:
    """Return the PostgreSQL SQLAlchemy payment repository bound to the request session."""
    return SqlAlchemyPaymentRepository(db)


def get_payment_job_gateway(db: DbSessionDep) -> PaymentJobGateway:
    """Return the PostgreSQL PaymentJobGateway reading/locking `service_job`."""
    return SqlAlchemyPaymentJobGateway(db)


def get_warranty_repository(db: DbSessionDep) -> WarrantyRepository:
    """Return the PostgreSQL SQLAlchemy warranty repository bound to the request session."""
    return SqlAlchemyWarrantyRepository(db)


def get_warranty_target_gateway(db: DbSessionDep) -> WarrantyTargetGateway:
    """Return the PostgreSQL read-only WarrantyTargetGateway bound to device and service_job."""
    return SqlAlchemyWarrantyTargetGateway(db)


def get_token_revocation_store_dep(settings: SettingsDep) -> TokenRevocationStore:
    """Return the configured token revocation store, failing closed if durable store is absent."""
    if settings.token_revocation_backend == "memory":
        return get_token_revocation_store()
    return UnconfiguredTokenRevocationStore(settings.token_revocation_backend)


def get_login_rate_limiter_dep() -> LoginRateLimiter:
    """Return the active login rate limiter dependency."""
    return get_login_rate_limiter()


def get_failed_login_tracker_dep(settings: SettingsDep) -> FailedLoginTracker:
    """Return the configured account-level failed-login tracker (fails closed until DB approved)."""
    if settings.failed_login_backend == "memory":
        return get_failed_login_tracker()
    return UnconfiguredFailedLoginTracker(settings.failed_login_backend)


StaffUserRepoDep = Annotated[StaffUserRepository, Depends(get_staff_user_repository)]
RoleRepoDep = Annotated[RoleRepository, Depends(get_role_repository)]
AuditLogRepoDep = Annotated[AuditLogRepository, Depends(get_audit_log_repository)]
TechnicianRepoDep = Annotated[TechnicianRepository, Depends(get_technician_repository)]
SkillRepoDep = Annotated[SkillRepository, Depends(get_skill_repository)]
AvailabilityRepoDep = Annotated[AvailabilityRepository, Depends(get_availability_repository)]
AppointmentRepoDep = Annotated[AppointmentRepository, Depends(get_appointment_repository)]
JobLookupGatewayDep = Annotated[JobLookupGateway, Depends(get_job_lookup_gateway)]
AssignmentRepoDep = Annotated[AssignmentRepository, Depends(get_assignment_repository)]
JobWorkflowGatewayDep = Annotated[JobWorkflowGateway, Depends(get_job_workflow_gateway)]
AssignedWorkRepoDep = Annotated[AssignedWorkRepository, Depends(get_assigned_work_repository)]
PaymentRepoDep = Annotated[PaymentRepository, Depends(get_payment_repository)]
PaymentJobGatewayDep = Annotated[PaymentJobGateway, Depends(get_payment_job_gateway)]
WarrantyRepoDep = Annotated[WarrantyRepository, Depends(get_warranty_repository)]
WarrantyTargetGatewayDep = Annotated[WarrantyTargetGateway, Depends(get_warranty_target_gateway)]
TokenRevocationStoreDep = Annotated[TokenRevocationStore, Depends(get_token_revocation_store_dep)]
LoginRateLimiterDep = Annotated[LoginRateLimiter, Depends(get_login_rate_limiter_dep)]
FailedLoginTrackerDep = Annotated[FailedLoginTracker, Depends(get_failed_login_tracker_dep)]


def get_auth_service(
    user_repo: StaffUserRepoDep,
    revocation_store: TokenRevocationStoreDep,
    failed_login_tracker: FailedLoginTrackerDep,
    audit_repo: AuditLogRepoDep,
    settings: SettingsDep,
) -> AuthService:
    """Construct the request-scoped AuthService."""
    return AuthService(
        user_repo=user_repo,
        revocation_store=revocation_store,
        settings=settings,
        failed_login_tracker=failed_login_tracker,
        audit_repo=audit_repo,
    )


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_staff_user_admin_service(
    user_repo: StaffUserRepoDep,
    role_repo: RoleRepoDep,
    revocation_store: TokenRevocationStoreDep,
    audit_repo: AuditLogRepoDep,
) -> StaffUserAdminService:
    """Construct the request-scoped StaffUserAdminService."""
    return StaffUserAdminService(
        user_repo=user_repo,
        role_repo=role_repo,
        revocation_store=revocation_store,
        audit_repo=audit_repo,
    )


StaffUserAdminServiceDep = Annotated[
    StaffUserAdminService,
    Depends(get_staff_user_admin_service),
]


def get_parts_service(part_repo: PartRepoDep) -> PartsService:
    """Construct the PartsService for the current request."""
    return PartsService(part_repo=part_repo)


PartsServiceDep = Annotated[
    PartsService,
    Depends(get_parts_service),
]


def get_stock_location_service(
    location_repo: StockLocationRepoDep,
    audit_repo: AuditLogRepoDep,
) -> StockLocationService:
    """Construct the StockLocationService for the current request."""
    return StockLocationService(
        location_repo=location_repo,
        audit_repo=audit_repo,
    )


StockLocationServiceDep = Annotated[
    StockLocationService,
    Depends(get_stock_location_service),
]


def get_stock_balance_service(
    balance_repo: StockBalanceRepoDep,
    location_repo: StockLocationRepoDep,
    part_repo: PartRepoDep,
    audit_repo: AuditLogRepoDep,
) -> StockBalanceService:
    """Construct the StockBalanceService for the current request."""
    return StockBalanceService(
        balance_repo=balance_repo,
        location_repo=location_repo,
        part_repo=part_repo,
        audit_repo=audit_repo,
    )


StockBalanceServiceDep = Annotated[
    StockBalanceService,
    Depends(get_stock_balance_service),
]


def get_part_request_service(
    request_repo: PartRequestRepoDep,
    audit_repo: AuditLogRepoDep,
) -> PartRequestService:
    """Construct the PartRequestService for the current request."""
    return PartRequestService(
        request_repo=request_repo,
        audit_repo=audit_repo,
    )


PartRequestServiceDep = Annotated[
    PartRequestService,
    Depends(get_part_request_service),
]


def get_part_issue_service(
    issue_repo: PartIssueRepoDep,
    audit_repo: AuditLogRepoDep,
) -> PartIssueService:
    """Construct the PartIssueService for the current request."""
    return PartIssueService(
        issue_repo=issue_repo,
        audit_repo=audit_repo,
    )


PartIssueServiceDep = Annotated[
    PartIssueService,
    Depends(get_part_issue_service),
]


def get_part_consumption_service(
    consumption_repo: PartConsumptionRepoDep,
    audit_repo: AuditLogRepoDep,
) -> PartConsumptionService:
    """Construct the PartConsumptionService for the current request."""
    return PartConsumptionService(
        consumption_repo=consumption_repo,
        audit_repo=audit_repo,
    )


PartConsumptionServiceDep = Annotated[
    PartConsumptionService,
    Depends(get_part_consumption_service),
]


def get_part_return_service(
    return_repo: PartReturnRepoDep,
    audit_repo: AuditLogRepoDep,
) -> PartReturnService:
    """Construct the PartReturnService for the current request."""
    return PartReturnService(
        return_repo=return_repo,
        audit_repo=audit_repo,
    )


PartReturnServiceDep = Annotated[
    PartReturnService,
    Depends(get_part_return_service),
]


def get_parts_reconciliation_service(
    reconciliation_repo: PartsReconciliationRepoDep,
    audit_repo: AuditLogRepoDep,
) -> PartsReconciliationService:
    """Construct the PartsReconciliationService for the current request."""
    return PartsReconciliationService(
        reconciliation_repo=reconciliation_repo,
        audit_repo=audit_repo,
    )


PartsReconciliationServiceDep = Annotated[
    PartsReconciliationService,
    Depends(get_parts_reconciliation_service),
]


def get_inventory_reports_service(
    reports_repo: InventoryReportsRepoDep,
    reconciliation_repo: PartsReconciliationRepoDep,
) -> InventoryReportsService:
    """Construct the InventoryReportsService for the current request."""
    return InventoryReportsService(
        reports_repo=reports_repo,
        reconciliation_repo=reconciliation_repo,
    )


InventoryReportsServiceDep = Annotated[
    InventoryReportsService,
    Depends(get_inventory_reports_service),
]


def get_technician_service(
    technician_repo: TechnicianRepoDep,
    user_repo: StaffUserRepoDep,
    audit_repo: AuditLogRepoDep,
) -> TechnicianService:
    """Construct the request-scoped TechnicianService."""
    return TechnicianService(
        technician_repo=technician_repo,
        user_repo=user_repo,
        audit_repo=audit_repo,
    )


TechnicianServiceDep = Annotated[TechnicianService, Depends(get_technician_service)]


def get_skill_service(
    skill_repo: SkillRepoDep,
    technician_repo: TechnicianRepoDep,
    audit_repo: AuditLogRepoDep,
) -> SkillService:
    """Construct the request-scoped SkillService."""
    return SkillService(
        skill_repo=skill_repo,
        technician_repo=technician_repo,
        audit_repo=audit_repo,
    )


SkillServiceDep = Annotated[SkillService, Depends(get_skill_service)]


def get_availability_service(
    availability_repo: AvailabilityRepoDep,
    technician_repo: TechnicianRepoDep,
    audit_repo: AuditLogRepoDep,
) -> AvailabilityService:
    """Construct the request-scoped AvailabilityService."""
    return AvailabilityService(
        availability_repo=availability_repo,
        technician_repo=technician_repo,
        audit_repo=audit_repo,
    )


AvailabilityServiceDep = Annotated[AvailabilityService, Depends(get_availability_service)]


def get_appointment_service(
    appointment_repo: AppointmentRepoDep,
    technician_repo: TechnicianRepoDep,
    job_gateway: JobLookupGatewayDep,
    availability_repo: AvailabilityRepoDep,
    audit_repo: AuditLogRepoDep,
) -> AppointmentService:
    """Construct the request-scoped AppointmentService."""
    return AppointmentService(
        appointment_repo=appointment_repo,
        technician_repo=technician_repo,
        job_gateway=job_gateway,
        availability_repo=availability_repo,
        audit_repo=audit_repo,
    )


AppointmentServiceDep = Annotated[AppointmentService, Depends(get_appointment_service)]


def get_assignment_service(
    assignment_repo: AssignmentRepoDep,
    technician_repo: TechnicianRepoDep,
    job_gateway: JobWorkflowGatewayDep,
    audit_repo: AuditLogRepoDep,
) -> AssignmentService:
    """Construct the request-scoped AssignmentService."""
    return AssignmentService(
        assignment_repo=assignment_repo,
        technician_repo=technician_repo,
        job_gateway=job_gateway,
        audit_repo=audit_repo,
    )


AssignmentServiceDep = Annotated[AssignmentService, Depends(get_assignment_service)]


def get_assigned_work_service(
    work_repo: AssignedWorkRepoDep,
    technician_repo: TechnicianRepoDep,
    audit_repo: AuditLogRepoDep,
) -> AssignedWorkService:
    """Construct the request-scoped AssignedWorkService."""
    return AssignedWorkService(
        work_repo=work_repo,
        technician_repo=technician_repo,
        audit_repo=audit_repo,
    )


AssignedWorkServiceDep = Annotated[AssignedWorkService, Depends(get_assigned_work_service)]


def get_payment_service(
    payment_repo: PaymentRepoDep,
    job_gateway: PaymentJobGatewayDep,
    audit_repo: AuditLogRepoDep,
) -> PaymentService:
    """Construct the request-scoped PaymentService."""
    return PaymentService(
        payment_repo=payment_repo,
        job_gateway=job_gateway,
        audit_repo=audit_repo,
    )


PaymentServiceDep = Annotated[PaymentService, Depends(get_payment_service)]


def get_warranty_service(
    warranty_repo: WarrantyRepoDep,
    target_gateway: WarrantyTargetGatewayDep,
    audit_repo: AuditLogRepoDep,
) -> WarrantyService:
    """Construct the request-scoped WarrantyService."""
    return WarrantyService(
        warranty_repo=warranty_repo,
        target_gateway=target_gateway,
        audit_repo=audit_repo,
    )


WarrantyServiceDep = Annotated[WarrantyService, Depends(get_warranty_service)]


def get_dashboard_service() -> DashboardService:
    """Construct the DashboardService backed by MockDashboardDataProvider until M1-09 lands."""
    return DashboardService(provider=MockDashboardDataProvider())


DashboardServiceDep = Annotated[DashboardService, Depends(get_dashboard_service)]


def get_current_token_claims(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    auth_service: AuthServiceDep,
) -> AccessTokenClaims:
    """Extract, decode, and verify a non-revoked Bearer JWT from the Authorization header."""
    if (
        credentials is None
        or credentials.scheme.lower() != "bearer"
        or not credentials.credentials.strip()
    ):
        raise UnauthorizedError("Authentication required.", code="AUTHENTICATION_REQUIRED")
    return auth_service.verify_bearer_token(credentials.credentials)


CurrentTokenClaimsDep = Annotated[AccessTokenClaims, Depends(get_current_token_claims)]


def get_current_active_user(
    claims: CurrentTokenClaimsDep,
    auth_service: AuthServiceDep,
) -> StaffUserRecord:
    """Resolve and verify the currently authenticated active staff user."""
    return auth_service.resolve_active_user(claims)


CurrentUserDep = Annotated[StaffUserRecord, Depends(get_current_active_user)]


def require_roles(*allowed_roles: StaffRole) -> Callable[..., StaffUserRecord]:
    """Build a FastAPI dependency enforcing that the active user holds an allowed role."""
    if not allowed_roles:
        raise ValueError("require_roles must specify at least one StaffRole.")
    required = tuple(dict.fromkeys(allowed_roles))

    def _dependency(current_user: CurrentUserDep) -> StaffUserRecord:
        if not has_any_role(current_user.roles, required):
            raise ForbiddenError(
                "You do not have the required role to perform this action.",
                code="INSUFFICIENT_ROLE",
            )
        return current_user

    return _dependency


def require_permissions(*required_permissions: Permission) -> Callable[..., StaffUserRecord]:
    """Build a FastAPI dependency enforcing that the active user holds all required permissions."""
    if not required_permissions:
        raise ValueError("require_permissions must specify at least one Permission.")
    required = tuple(dict.fromkeys(required_permissions))

    def _dependency(current_user: CurrentUserDep) -> StaffUserRecord:
        if not has_all_permissions(current_user.roles, required):
            raise ForbiddenError(
                "You do not have permission to perform this action.",
                code="INSUFFICIENT_PERMISSIONS",
            )
        return current_user

    return _dependency


# Reusable role dependencies (KAN-199, KAN-201, KAN-202, KAN-203)
require_manager = require_roles(StaffRole.MANAGER)
require_technician = require_roles(StaffRole.TECHNICIAN)
require_front_desk = require_roles(StaffRole.FRONT_DESK)

ManagerUserDep = Annotated[StaffUserRecord, Depends(require_manager)]
TechnicianUserDep = Annotated[StaffUserRecord, Depends(require_technician)]
FrontDeskUserDep = Annotated[StaffUserRecord, Depends(require_front_desk)]

# Reusable domain permission guards for M3, M4, M5, and M6 routers
UserAdminDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.USERS_MANAGE, Permission.ROLES_ASSIGN)),
]
PartsCatalogueManagerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_CATALOGUE_MANAGE)),
]
PartsApproverDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_APPROVE)),
]
PartsIssuerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_ISSUE)),
]
JobAssignerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.JOBS_ASSIGN)),
]
DiagnosisRecorderDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.DIAGNOSIS_RECORD)),
]
PartsRequesterDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_REQUEST_CREATE)),
]


def require_technician_parts_requester(current_user: CurrentUserDep) -> StaffUserRecord:
    """Require an active TECHNICIAN holding PARTS_REQUEST_CREATE for M6-03 endpoints."""
    if not has_any_role(current_user.roles, (StaffRole.TECHNICIAN,)):
        raise ForbiddenError(
            "Only authorized technicians can create or view their own parts requests.",
            code="INSUFFICIENT_ROLE",
        )
    if not has_all_permissions(current_user.roles, (Permission.PARTS_REQUEST_CREATE,)):
        raise ForbiddenError(
            "You do not have permission to perform this action.",
            code="INSUFFICIENT_PERMISSIONS",
        )
    return current_user


TechnicianPartsRequesterDep = Annotated[
    StaffUserRecord,
    Depends(require_technician_parts_requester),
]
PartsConsumptionRecorderDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_CONSUMPTION_RECORD)),
]
PartsConsumptionViewerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_CONSUMPTION_VIEW)),
]
PartsReturnRecorderDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_RETURN_RECORD)),
]
PartsReturnViewerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PARTS_RETURN_VIEW)),
]
PartsReconciliationViewerDep = Annotated[
    StaffUserRecord,
    Depends(
        require_permissions(
            Permission.PARTS_CONSUMPTION_VIEW,
            Permission.PARTS_RETURN_VIEW,
        )
    ),
]
StockAdjusterDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.STOCK_ADJUST)),
]
ServiceIntakeDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.SERVICE_REQUESTS_CREATE)),
]
PaymentRecorderDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PAYMENTS_RECORD)),
]


# Reusable dashboard & reporting visibility dependencies (M3-07 / KAN-185 foundation)
def require_dashboard_visibility(
    scope: DashboardScope,
) -> Callable[..., VisibilityContext]:
    """Build a FastAPI dependency enforcing role-scoped dashboard visibility."""

    def _dependency(current_user: CurrentUserDep) -> VisibilityContext:
        return resolve_dashboard_visibility(current_user, scope)

    return _dependency


ManagerDashboardVisibilityDep = Annotated[
    VisibilityContext,
    Depends(require_dashboard_visibility(DashboardScope.MANAGER)),
]
TechnicianDashboardVisibilityDep = Annotated[
    VisibilityContext,
    Depends(require_dashboard_visibility(DashboardScope.TECHNICIAN)),
]
FrontDeskDashboardVisibilityDep = Annotated[
    VisibilityContext,
    Depends(require_dashboard_visibility(DashboardScope.FRONT_DESK)),
]
ManagementReportViewerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.REPORTS_MANAGEMENT_VIEW)),
]
OperationalReportViewerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.REPORTS_OPERATIONAL_VIEW)),
]
