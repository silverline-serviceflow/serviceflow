"""Comprehensive tests for M3-04 Role-Based Authorization (KAN-198..KAN-204)."""

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import (
    DiagnosisRecorderDep,
    FrontDeskUserDep,
    JobAssignerDep,
    ManagerUserDep,
    PartsApproverDep,
    PartsConsumptionRecorderDep,
    PartsRequesterDep,
    PartsReturnRecorderDep,
    PaymentRecorderDep,
    ServiceIntakeDep,
    TechnicianUserDep,
    get_audit_log_repository,
    get_failed_login_tracker_dep,
    get_login_rate_limiter_dep,
    get_role_repository,
    get_staff_user_repository,
    get_token_revocation_store_dep,
    require_permissions,
    require_roles,
)
from app.core.config import Settings, get_settings
from app.core.rbac import (
    APPROVED_ROLE_NAMES,
    Permission,
    StaffRole,
    load_standard_roles,
    permissions_for_roles,
    seed_standard_roles,
)
from app.core.security import (
    InMemoryFailedLoginTracker,
    InMemoryLoginRateLimiter,
    InMemoryTokenRevocationStore,
)
from app.main import create_application
from app.repositories.staff_users import (
    InMemoryAuditLogRepository,
    InMemoryRoleRepository,
    InMemoryStaffUserRepository,
    StaffUserRecord,
)
from tests.conftest import TEST_STAFF_PASSWORD


def _build_rbac_test_app(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
) -> tuple[FastAPI, list[str]]:
    """Attach synthetic probe routes exercising every reusable RBAC dependency."""
    app = create_application(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_role_repository] = lambda: role_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: InMemoryLoginRateLimiter(
        max_attempts=50,
        window_seconds=60,
    )
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: InMemoryFailedLoginTracker(
        max_attempts=50,
        window_seconds=900,
        lockout_seconds=300,
    )

    executed_actions: list[str] = []

    @app.post("/probe/manager-only")
    def probe_manager_only(user: ManagerUserDep) -> dict[str, str]:
        executed_actions.append("manager-only")
        return {"actor": user.username}

    @app.post("/probe/parts-approve")
    def probe_parts_approve(user: PartsApproverDep) -> dict[str, str]:
        executed_actions.append("parts-approve")
        return {"actor": user.username}

    @app.post("/probe/job-assign")
    def probe_job_assign(user: JobAssignerDep) -> dict[str, str]:
        executed_actions.append("job-assign")
        return {"actor": user.username}

    @app.post("/probe/technician-only")
    def probe_technician_only(user: TechnicianUserDep) -> dict[str, str]:
        executed_actions.append("technician-only")
        return {"actor": user.username}

    @app.post("/probe/diagnosis")
    def probe_diagnosis(user: DiagnosisRecorderDep) -> dict[str, str]:
        executed_actions.append("diagnosis")
        return {"actor": user.username}

    @app.post("/probe/parts-request")
    def probe_parts_request(user: PartsRequesterDep) -> dict[str, str]:
        executed_actions.append("parts-request")
        return {"actor": user.username}

    @app.post("/probe/parts-consumption")
    def probe_parts_consumption(user: PartsConsumptionRecorderDep) -> dict[str, str]:
        executed_actions.append("parts-consumption")
        return {"actor": user.username}

    @app.post("/probe/parts-return")
    def probe_parts_return(user: PartsReturnRecorderDep) -> dict[str, str]:
        executed_actions.append("parts-return")
        return {"actor": user.username}

    @app.post("/probe/front-desk-only")
    def probe_front_desk_only(user: FrontDeskUserDep) -> dict[str, str]:
        executed_actions.append("front-desk-only")
        return {"actor": user.username}

    @app.post("/probe/service-intake")
    def probe_service_intake(user: ServiceIntakeDep) -> dict[str, str]:
        executed_actions.append("service-intake")
        return {"actor": user.username}

    @app.post("/probe/payment-record")
    def probe_payment_record(user: PaymentRecorderDep) -> dict[str, str]:
        executed_actions.append("payment-record")
        return {"actor": user.username}

    @app.post("/probe/manager-or-desk")
    def probe_manager_or_desk(
        user: StaffUserRecord = Depends(require_roles(StaffRole.MANAGER, StaffRole.FRONT_DESK)),
    ) -> dict[str, str]:
        executed_actions.append("manager-or-desk")
        return {"actor": user.username}

    return app, executed_actions


def _login_headers(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ---------------------------------------------------------------------------
# KAN-198: Standard three roles seeding and validation
# ---------------------------------------------------------------------------
def test_only_three_approved_roles_exist() -> None:
    assert APPROVED_ROLE_NAMES == {"MANAGER", "TECHNICIAN", "FRONT_DESK"}
    assert len(list(StaffRole)) == 3
    for disallowed in ("PARTS_CONTROLLER", "OWNER_MANAGER", "CUSTOMER", "ADMIN"):
        with pytest.raises(ValueError):
            StaffRole(disallowed)


def test_seed_and_load_standard_roles_are_idempotent() -> None:
    empty_repo = InMemoryRoleRepository(preseed=False)
    with pytest.raises(RuntimeError, match="Missing required standard roles"):
        load_standard_roles(empty_repo)

    first = seed_standard_roles(empty_repo)
    second = seed_standard_roles(empty_repo)

    assert len(first) == 3
    assert [r.role_id for r in first] == [r.role_id for r in second]
    loaded = load_standard_roles(empty_repo)
    assert set(loaded.keys()) == {
        StaffRole.MANAGER,
        StaffRole.TECHNICIAN,
        StaffRole.FRONT_DESK,
    }


def test_dependency_factories_reject_empty_requirements() -> None:
    with pytest.raises(ValueError, match="at least one StaffRole"):
        require_roles()
    with pytest.raises(ValueError, match="at least one Permission"):
        require_permissions()


def test_role_permission_matrix_respects_boundaries() -> None:
    manager_perms = permissions_for_roles([StaffRole.MANAGER])
    tech_perms = permissions_for_roles([StaffRole.TECHNICIAN])
    desk_perms = permissions_for_roles([StaffRole.FRONT_DESK])

    assert Permission.USERS_MANAGE in manager_perms
    assert Permission.PARTS_APPROVE in manager_perms
    assert Permission.JOBS_ASSIGN in manager_perms

    assert Permission.USERS_MANAGE not in tech_perms
    assert Permission.PARTS_APPROVE not in tech_perms
    assert Permission.PARTS_ISSUE not in tech_perms
    assert Permission.PAYMENTS_RECORD not in tech_perms
    assert Permission.DIAGNOSIS_RECORD in tech_perms
    assert Permission.PARTS_REQUEST_CREATE in tech_perms
    assert Permission.PARTS_CONSUMPTION_RECORD in tech_perms
    assert Permission.PARTS_RETURN_RECORD in tech_perms

    assert Permission.SERVICE_REQUESTS_CREATE in desk_perms
    assert Permission.PAYMENTS_RECORD in desk_perms
    assert Permission.USERS_MANAGE not in desk_perms
    assert Permission.PARTS_APPROVE not in desk_perms
    assert Permission.DIAGNOSIS_RECORD not in desk_perms


# ---------------------------------------------------------------------------
# KAN-199, KAN-201, KAN-202, KAN-203, KAN-204: End-to-end RBAC route matrix
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("path", "manager_status", "tech_status", "desk_status"),
    [
        # KAN-201: Manager-only endpoints
        ("/probe/manager-only", 200, 403, 403),
        ("/probe/parts-approve", 200, 403, 403),
        ("/probe/job-assign", 200, 403, 403),
        # KAN-202: Technician operations
        ("/probe/technician-only", 403, 200, 403),
        ("/probe/diagnosis", 403, 200, 403),
        ("/probe/parts-consumption", 403, 200, 403),
        ("/probe/parts-return", 403, 200, 403),
        ("/probe/parts-request", 200, 200, 403),
        # KAN-203: Front Desk operations
        ("/probe/front-desk-only", 403, 403, 200),
        ("/probe/service-intake", 200, 403, 200),
        ("/probe/payment-record", 200, 403, 200),
        ("/probe/manager-or-desk", 200, 403, 200),
    ],
)
def test_rbac_enforcement_across_three_roles_without_side_effects_on_denial(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
    seeded_staff_users: dict[str, StaffUserRecord],
    path: str,
    manager_status: int,
    tech_status: int,
    desk_status: int,
) -> None:
    app, executed_actions = _build_rbac_test_app(
        test_settings,
        staff_user_repo,
        role_repo,
        token_revocation_store,
    )
    with TestClient(app) as client:
        # Unauthenticated request always fails with 401 and zero side effects.
        unauth_resp = client.post(path)
        assert unauth_resp.status_code == 401
        assert unauth_resp.headers.get("www-authenticate") == "Bearer"
        assert executed_actions == []

        role_expectations = [
            ("manager.user", manager_status),
            ("tech.user", tech_status),
            ("desk.user", desk_status),
        ]
        for username, expected_status in role_expectations:
            executed_actions.clear()
            headers = _login_headers(client, username)
            resp = client.post(path, headers=headers)
            assert resp.status_code == expected_status
            if expected_status == 200:
                assert resp.json() == {"actor": username}
                assert len(executed_actions) == 1
            else:
                assert resp.json()["code"] in {"INSUFFICIENT_ROLE", "INSUFFICIENT_PERMISSIONS"}
                assert executed_actions == []


def test_live_role_change_immediately_revokes_previous_privileges(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    app, executed_actions = _build_rbac_test_app(
        test_settings,
        staff_user_repo,
        role_repo,
        token_revocation_store,
    )
    manager = seeded_staff_users["manager"]

    with TestClient(app) as client:
        headers = _login_headers(client, manager.username)
        assert client.post("/probe/parts-approve", headers=headers).status_code == 200
        assert len(executed_actions) == 1

        # Demote user's role in repository after token was already issued.
        staff_user_repo.set_roles(manager.user_id, [StaffRole.FRONT_DESK])

        denied = client.post("/probe/parts-approve", headers=headers)
        assert denied.status_code == 403
        assert denied.json()["code"] == "INSUFFICIENT_PERMISSIONS"
        assert len(executed_actions) == 1


def test_multi_role_staff_member_receives_union_of_assigned_role_permissions(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
) -> None:
    from app.core.security import hash_password

    staff_user_repo.create(
        full_name="Dual Role Lead",
        email="dual.lead@silverline.example.com",
        username="dual.lead",
        password_hash=hash_password(TEST_STAFF_PASSWORD),
        phone=None,
        roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
        is_active=True,
    )
    union_perms = permissions_for_roles([StaffRole.MANAGER, StaffRole.TECHNICIAN])
    assert Permission.USERS_MANAGE in union_perms
    assert Permission.DIAGNOSIS_RECORD in union_perms
    assert Permission.PARTS_CONSUMPTION_RECORD in union_perms

    app, executed_actions = _build_rbac_test_app(
        test_settings,
        staff_user_repo,
        role_repo,
        token_revocation_store,
    )
    with TestClient(app) as client:
        headers = _login_headers(client, "dual.lead")
        assert client.post("/probe/manager-only", headers=headers).status_code == 200
        assert client.post("/probe/technician-only", headers=headers).status_code == 200
        assert client.post("/probe/diagnosis", headers=headers).status_code == 200
        assert client.post("/probe/parts-approve", headers=headers).status_code == 200
        # Still denied Front-Desk-only route because FRONT_DESK role is not assigned.
        desk_resp = client.post("/probe/front-desk-only", headers=headers)
        assert desk_resp.status_code == 403
        assert desk_resp.json()["code"] == "INSUFFICIENT_ROLE"
        assert executed_actions == [
            "manager-only",
            "technician-only",
            "diagnosis",
            "parts-approve",
        ]
