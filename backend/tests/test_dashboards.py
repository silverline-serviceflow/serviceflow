"""Comprehensive tests for M3-07 role-specific mock dashboard APIs (/api/v1/dashboards/*)."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.core.rbac import StaffRole
from app.core.security import hash_password
from app.repositories.staff_users import InMemoryStaffUserRepository, StaffUserRecord
from tests.conftest import TEST_STAFF_PASSWORD


def _login(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


class TestDashboardAuthenticationAndRoleVisibility:
    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/dashboards/manager",
            "/api/v1/dashboards/technician",
            "/api/v1/dashboards/front-desk",
        ],
    )
    def test_dashboards_require_authentication(self, client: TestClient, path: str) -> None:
        resp = client.get(path)
        assert resp.status_code == 401
        assert resp.json()["code"] == "AUTHENTICATION_REQUIRED"
        assert resp.headers.get("www-authenticate") == "Bearer"

    @pytest.mark.parametrize(
        ("path", "manager_code", "tech_code", "desk_code"),
        [
            ("/api/v1/dashboards/manager", 200, 403, 403),
            ("/api/v1/dashboards/technician", 403, 200, 403),
            ("/api/v1/dashboards/front-desk", 403, 403, 200),
        ],
    )
    def test_single_role_users_can_only_access_their_own_dashboard(
        self,
        client: TestClient,
        seeded_staff_users: dict[str, StaffUserRecord],
        path: str,
        manager_code: int,
        tech_code: int,
        desk_code: int,
    ) -> None:
        cases = [
            ("manager.user", manager_code),
            ("tech.user", tech_code),
            ("desk.user", desk_code),
        ]
        for username, expected in cases:
            headers = _login(client, username)
            resp = client.get(path, headers=headers)
            assert resp.status_code == expected
            if expected == 200:
                assert resp.json()["data_source"] == "mock"
                assert resp.headers.get("x-api-version") == "v1"
            else:
                assert resp.json()["code"] == "DASHBOARD_SCOPE_FORBIDDEN"

    def test_multi_role_user_can_access_all_assigned_dashboards(
        self,
        client: TestClient,
        staff_user_repo: InMemoryStaffUserRepository,
    ) -> None:
        staff_user_repo.create(
            full_name="Lead Manager Tech",
            email="lead.mt@silverline.example.com",
            username="lead.mt",
            password_hash=hash_password(TEST_STAFF_PASSWORD),
            phone=None,
            roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
            is_active=True,
        )
        headers = _login(client, "lead.mt")

        mgr_resp = client.get("/api/v1/dashboards/manager", headers=headers)
        tech_resp = client.get("/api/v1/dashboards/technician", headers=headers)
        desk_resp = client.get("/api/v1/dashboards/front-desk", headers=headers)

        assert mgr_resp.status_code == 200
        assert tech_resp.status_code == 200
        assert desk_resp.status_code == 403
        assert desk_resp.json()["code"] == "DASHBOARD_SCOPE_FORBIDDEN"


class TestDashboardPayloadsPaginationAndDateFilters:
    def test_manager_dashboard_returns_mock_metrics_and_echoes_date_range(
        self,
        client: TestClient,
        seeded_staff_users: dict[str, StaffUserRecord],
    ) -> None:
        headers = _login(client, "manager.user")
        resp = client.get(
            "/api/v1/dashboards/manager?date_from=2026-04-01&date_to=2026-04-30",
            headers=headers,
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["data_source"] == "mock"
        assert body["date_range"] == {"date_from": "2026-04-01", "date_to": "2026-04-30"}
        assert body["job_summary"]["open_jobs"] >= 0
        assert body["pending_approvals"]["pending_part_requests"] >= 0
        assert len(body["technician_workload"]) >= 1
        assert Decimal(body["payment_summary"]["total_collected_amount"]) >= Decimal("0.00")
        assert Decimal(body["payment_summary"]["outstanding_balance_amount"]) >= Decimal("0.00")

    def test_technician_dashboard_scopes_user_paginates_and_filters_by_date(
        self,
        client: TestClient,
        seeded_staff_users: dict[str, StaffUserRecord],
    ) -> None:
        tech = seeded_staff_users["technician"]
        headers = _login(client, tech.username)

        page1 = client.get("/api/v1/dashboards/technician?page=1&page_size=2", headers=headers)
        assert page1.status_code == 200
        body1 = page1.json()
        assert body1["data_source"] == "mock"
        assert body1["technician_user_id"] == str(tech.user_id)
        assert body1["assigned_jobs"]["page"] == 1
        assert body1["assigned_jobs"]["page_size"] == 2
        assert len(body1["assigned_jobs"]["items"]) == 2
        assert body1["assigned_jobs"]["total"] == 3
        assert body1["assigned_jobs"]["total_pages"] == 2
        assert body1["upcoming_appointments_count"] == len(body1["upcoming_appointments"])
        assert body1["outstanding_custody_items_count"] == len(body1["outstanding_parts_custody"])

        page2 = client.get("/api/v1/dashboards/technician?page=2&page_size=2", headers=headers)
        assert page2.status_code == 200
        body2 = page2.json()
        assert len(body2["assigned_jobs"]["items"]) == 1
        assert body2["assigned_jobs"]["page"] == 2
        assert body2["assigned_jobs"]["total_pages"] == 2

        historical = client.get(
            "/api/v1/dashboards/technician?date_from=2020-01-01&date_to=2020-01-31",
            headers=headers,
        )
        assert historical.status_code == 200
        hist_body = historical.json()
        assert hist_body["assigned_jobs_count"] == 0
        assert hist_body["assigned_jobs"]["items"] == []
        assert hist_body["upcoming_appointments_count"] == 0

    def test_front_desk_dashboard_paginates_and_filters_by_date(
        self,
        client: TestClient,
        seeded_staff_users: dict[str, StaffUserRecord],
    ) -> None:
        headers = _login(client, "desk.user")

        resp = client.get("/api/v1/dashboards/front-desk?page=1&page_size=2", headers=headers)
        assert resp.status_code == 200
        body = resp.json()
        assert body["data_source"] == "mock"
        assert body["intake_summary"]["new_requests_count"] >= 0
        assert body["recent_service_requests"]["page"] == 1
        assert body["recent_service_requests"]["page_size"] == 2
        assert len(body["recent_service_requests"]["items"]) == 2
        assert body["recent_service_requests"]["total"] == 3
        assert body["recent_service_requests"]["total_pages"] == 2

        historical = client.get(
            "/api/v1/dashboards/front-desk?date_from=2020-01-01&date_to=2020-01-31",
            headers=headers,
        )
        assert historical.status_code == 200
        assert historical.json()["recent_service_requests"]["total"] == 0
        assert historical.json()["recent_service_requests"]["items"] == []

    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/dashboards/manager",
            "/api/v1/dashboards/technician",
            "/api/v1/dashboards/front-desk",
        ],
    )
    def test_inverted_date_range_returns_400_invalid_date_range(
        self,
        client: TestClient,
        staff_user_repo: InMemoryStaffUserRepository,
        path: str,
    ) -> None:
        staff_user_repo.create(
            full_name="All Roles Staff",
            email="all.roles@silverline.example.com",
            username="all.roles",
            password_hash=hash_password(TEST_STAFF_PASSWORD),
            phone=None,
            roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN, StaffRole.FRONT_DESK],
            is_active=True,
        )
        headers = _login(client, "all.roles")
        resp = client.get(f"{path}?date_from=2026-05-10&date_to=2026-05-01", headers=headers)
        assert resp.status_code == 400
        assert resp.json()["code"] == "INVALID_DATE_RANGE"

    def test_invalid_pagination_bounds_rejected_with_422(
        self,
        client: TestClient,
        seeded_staff_users: dict[str, StaffUserRecord],
    ) -> None:
        headers = _login(client, "tech.user")
        bad_page = client.get("/api/v1/dashboards/technician?page=0", headers=headers)
        bad_size = client.get("/api/v1/dashboards/technician?page_size=101", headers=headers)
        assert bad_page.status_code == 422
        assert bad_size.status_code == 422
