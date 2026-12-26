"""Tests for M3-07 role-based dashboard & reporting visibility foundations (KAN-184 / KAN-185)."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import (
    FrontDeskDashboardVisibilityDep,
    ManagementReportViewerDep,
    ManagerDashboardVisibilityDep,
    OperationalReportViewerDep,
    TechnicianDashboardVisibilityDep,
    get_audit_log_repository,
    get_failed_login_tracker_dep,
    get_login_rate_limiter_dep,
    get_role_repository,
    get_staff_user_repository,
    get_token_revocation_store_dep,
)
from app.api.query_params import DateRangeDep, PaginationDep
from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError
from app.core.reporting import (
    DashboardScope,
    enforce_technician_data_scope,
    resolve_dashboard_visibility,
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


def _build_visibility_probe_app(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
) -> FastAPI:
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

    @app.get("/probe/dashboard/manager")
    def probe_manager_dashboard(
        visibility: ManagerDashboardVisibilityDep,
        date_range: DateRangeDep,
    ) -> dict[str, object]:
        return {
            "scope": visibility.scope.value,
            "restricted_to_user_id": (
                str(visibility.restricted_to_user_id)
                if visibility.restricted_to_user_id is not None
                else None
            ),
            "date_from": str(date_range.date_from) if date_range.date_from else None,
        }

    @app.get("/probe/dashboard/technician")
    def probe_technician_dashboard(
        visibility: TechnicianDashboardVisibilityDep,
        pagination: PaginationDep,
    ) -> dict[str, object]:
        return {
            "scope": visibility.scope.value,
            "restricted_to_user_id": str(visibility.restricted_to_user_id),
            "page": pagination.page,
        }

    @app.get("/probe/dashboard/front-desk")
    def probe_front_desk_dashboard(
        visibility: FrontDeskDashboardVisibilityDep,
    ) -> dict[str, object]:
        return {
            "scope": visibility.scope.value,
            "restricted_to_user_id": visibility.restricted_to_user_id,
        }

    @app.get("/probe/reports/management")
    def probe_management_report(user: ManagementReportViewerDep) -> dict[str, str]:
        return {"actor": user.username}

    @app.get("/probe/reports/operational")
    def probe_operational_report(user: OperationalReportViewerDep) -> dict[str, str]:
        return {"actor": user.username}

    return app


def _login_headers(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_three_role_dashboards_are_mounted_and_unapproved_reports_are_absent(
    client: TestClient,
) -> None:
    paths = set(client.get("/openapi.json").json()["paths"].keys())
    assert "/api/v1/dashboards/manager" in paths
    assert "/api/v1/dashboards/technician" in paths
    assert "/api/v1/dashboards/front-desk" in paths
    assert not any("/reports" in path for path in paths)


@pytest.mark.parametrize(
    ("path", "manager_status", "tech_status", "desk_status"),
    [
        ("/probe/dashboard/manager", 200, 403, 403),
        ("/probe/dashboard/technician", 403, 200, 403),
        ("/probe/dashboard/front-desk", 403, 403, 200),
        ("/probe/reports/management", 200, 403, 403),
        ("/probe/reports/operational", 200, 403, 200),
    ],
)
def test_dashboard_and_report_visibility_enforced_per_role(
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
    app = _build_visibility_probe_app(
        test_settings,
        staff_user_repo,
        role_repo,
        token_revocation_store,
    )
    with TestClient(app) as client:
        assert client.get(path).status_code == 401

        for username, expected in [
            ("manager.user", manager_status),
            ("tech.user", tech_status),
            ("desk.user", desk_status),
        ]:
            resp = client.get(path, headers=_login_headers(client, username))
            assert resp.status_code == expected
            if expected == 200 and path == "/probe/dashboard/technician":
                assert resp.json()["restricted_to_user_id"] == str(
                    seeded_staff_users["technician"].user_id
                )
            elif expected == 200 and path == "/probe/dashboard/manager":
                assert resp.json()["restricted_to_user_id"] is None


def test_technician_visibility_blocks_cross_technician_record_access(
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    tech = seeded_staff_users["technician"]
    manager = seeded_staff_users["manager"]

    tech_visibility = resolve_dashboard_visibility(tech, DashboardScope.TECHNICIAN)
    assert tech_visibility.restricted_to_user_id == tech.user_id

    # Accessing own records is permitted.
    enforce_technician_data_scope(tech_visibility, tech.user_id)

    # Accessing another technician's records is rejected.
    with pytest.raises(ForbiddenError) as exc_info:
        enforce_technician_data_scope(tech_visibility, uuid.uuid4())
    assert exc_info.value.code == "CROSS_TECHNICIAN_ACCESS_FORBIDDEN"

    # Manager scope is unrestricted across technicians.
    manager_visibility = resolve_dashboard_visibility(manager, DashboardScope.MANAGER)
    assert manager_visibility.restricted_to_user_id is None
    enforce_technician_data_scope(manager_visibility, tech.user_id)
