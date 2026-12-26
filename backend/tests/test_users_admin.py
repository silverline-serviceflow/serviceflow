"""Comprehensive tests for M3-05 Staff User and Role Administration (KAN-192..KAN-197)."""

import logging
import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.rbac import StaffRole
from app.repositories.staff_users import InMemoryStaffUserRepository, StaffUserRecord
from tests.conftest import TEST_STAFF_PASSWORD


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ---------------------------------------------------------------------------
# KAN-192: Create staff user endpoint/schema
# ---------------------------------------------------------------------------
def test_manager_can_create_staff_user_and_new_user_can_login(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    caplog: pytest.LogCaptureFixture,
) -> None:
    headers = _auth_header(client, "manager.user")
    caplog.set_level(logging.DEBUG)

    new_password = "NewTechPass#2026"
    resp = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "full_name": "  Ruwan Bandara  ",
            "email": "Ruwan.Bandara@Silverline.Example.Com",
            "username": "Ruwan.Tech",
            "password": new_password,
            "phone": " +94771234567 ",
            "roles": ["TECHNICIAN", "TECHNICIAN"],
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["full_name"] == "Ruwan Bandara"
    assert body["email"] == "ruwan.bandara@silverline.example.com"
    assert body["username"] == "ruwan.tech"
    assert body["phone"] == "+94771234567"
    assert body["is_active"] is True
    assert body["roles"] == ["TECHNICIAN"]
    assert "password_hash" not in body
    assert new_password not in resp.text

    # Confirm password never leaked into logs.
    assert all(new_password not in r.getMessage() for r in caplog.records)

    # New staff member can authenticate immediately.
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "ruwan.tech", "password": new_password},
    )
    assert login_resp.status_code == 200
    assert login_resp.json()["user"]["username"] == "ruwan.tech"


@pytest.mark.parametrize(
    "weak_password",
    [
        "short1A",
        "alllowercase123",
        "ALLUPPERCASE123",
        "NoDigitsHere!",
        "Has Space123A",
    ],
)
def test_create_staff_user_rejects_weak_passwords_without_echoing_input(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    weak_password: str,
) -> None:
    headers = _auth_header(client, "manager.user")
    resp = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "full_name": "Test User",
            "email": "weakpw@silverline.example.com",
            "username": "weakpw.user",
            "password": weak_password,
            "roles": ["FRONT_DESK"],
        },
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"
    assert weak_password not in resp.text


# ---------------------------------------------------------------------------
# KAN-197: Duplicate username/email and invalid role assignment tests
# ---------------------------------------------------------------------------
def test_duplicate_username_and_email_rejected_case_insensitively(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    headers = _auth_header(client, "manager.user")

    dup_username = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "full_name": "Duplicate Username",
            "email": "unique.email@silverline.example.com",
            "username": "TECH.USER",
            "password": "ValidPassword123",
            "roles": ["TECHNICIAN"],
        },
    )
    assert dup_username.status_code == 409
    assert dup_username.json()["code"] == "DUPLICATE_USERNAME"

    dup_email = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "full_name": "Duplicate Email",
            "email": "DESK@SILVERLINE.EXAMPLE.COM",
            "username": "unique.username",
            "password": "ValidPassword123",
            "roles": ["FRONT_DESK"],
        },
    )
    assert dup_email.status_code == 409
    assert dup_email.json()["code"] == "DUPLICATE_EMAIL"


@pytest.mark.parametrize(
    "bad_roles",
    [
        [],
        ["PARTS_CONTROLLER"],
        ["CUSTOMER"],
        ["OWNER_MANAGER"],
        ["MANAGER", "SUPERADMIN"],
    ],
)
def test_invalid_roles_rejected_on_create_and_role_update(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    bad_roles: list[str],
) -> None:
    headers = _auth_header(client, "manager.user")
    tech = seeded_staff_users["technician"]

    create_resp = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "full_name": "Invalid Role User",
            "email": "badrole@silverline.example.com",
            "username": "badrole.user",
            "password": "ValidPassword123",
            "roles": bad_roles,
        },
    )
    assert create_resp.status_code == 422
    assert create_resp.json()["code"] == "VALIDATION_ERROR"

    update_resp = client.put(
        f"/api/v1/users/{tech.user_id}/roles",
        headers=headers,
        json={"roles": bad_roles},
    )
    assert update_resp.status_code == 422
    assert update_resp.json()["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------------------
# KAN-193: User list, filtering, sorting, pagination & detail endpoints
# ---------------------------------------------------------------------------
def test_manager_can_list_filter_sort_and_view_staff_users_and_roles(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    headers = _auth_header(client, "manager.user")

    roles_resp = client.get("/api/v1/users/roles", headers=headers)
    assert roles_resp.status_code == 200
    roles_payload = roles_resp.json()
    assert {r["role_name"] for r in roles_payload} == {
        "MANAGER",
        "TECHNICIAN",
        "FRONT_DESK",
    }
    display_by_name = {r["role_name"]: r["display_name"] for r in roles_payload}
    assert display_by_name["MANAGER"] == "Owner / Manager"

    list_resp = client.get(
        "/api/v1/users",
        headers=headers,
        params={"page": 1, "page_size": 2, "sort_by": "username", "sort_order": "asc"},
    )
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["total"] == 4
    assert body["page"] == 1
    assert body["page_size"] == 2
    assert body["total_pages"] == 2
    assert [u["username"] for u in body["items"]] == ["desk.user", "inactive.user"]
    assert all("password_hash" not in u for u in body["items"])

    filtered = client.get(
        "/api/v1/users",
        headers=headers,
        params={"is_active": True, "role": "TECHNICIAN", "search": "kasun"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["username"] == "tech.user"

    bad_sort = client.get("/api/v1/users", headers=headers, params={"sort_by": "password_hash"})
    assert bad_sort.status_code == 400
    assert bad_sort.json()["code"] == "INVALID_SORT_FIELD"

    tech_id = seeded_staff_users["technician"].user_id
    detail_resp = client.get(f"/api/v1/users/{tech_id}", headers=headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["username"] == "tech.user"

    missing_resp = client.get(f"/api/v1/users/{uuid.uuid4()}", headers=headers)
    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == "USER_NOT_FOUND"


# ---------------------------------------------------------------------------
# KAN-194: Account activation/deactivation
# ---------------------------------------------------------------------------
def test_manager_can_deactivate_and_reactivate_staff_account(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager_headers = _auth_header(client, "manager.user")
    tech = seeded_staff_users["technician"]
    tech_headers = _auth_header(client, tech.username)

    # Confirm technician can access /auth/me before deactivation.
    assert client.get("/api/v1/auth/me", headers=tech_headers).status_code == 200

    # Deactivate technician.
    deactivate_resp = client.patch(
        f"/api/v1/users/{tech.user_id}/status",
        headers=manager_headers,
        json={"is_active": False},
    )
    assert deactivate_resp.status_code == 200
    assert deactivate_resp.json()["is_active"] is False

    # Existing token is immediately rejected, and fresh login is rejected.
    me_after = client.get("/api/v1/auth/me", headers=tech_headers)
    assert me_after.status_code == 401
    login_after = client.post(
        "/api/v1/auth/login",
        json={"username": tech.username, "password": TEST_STAFF_PASSWORD},
    )
    assert login_after.status_code == 401

    # Reactivate technician; fresh login succeeds.
    reactivate_resp = client.patch(
        f"/api/v1/users/{tech.user_id}/status",
        headers=manager_headers,
        json={"is_active": True},
    )
    assert reactivate_resp.status_code == 200
    assert reactivate_resp.json()["is_active"] is True

    relogin = client.post(
        "/api/v1/auth/login",
        json={"username": tech.username, "password": TEST_STAFF_PASSWORD},
    )
    assert relogin.status_code == 200


def test_manager_cannot_deactivate_self_or_update_nonexistent_user_status(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    headers = _auth_header(client, manager.username)

    self_resp = client.patch(
        f"/api/v1/users/{manager.user_id}/status",
        headers=headers,
        json={"is_active": False},
    )
    assert self_resp.status_code == 422
    assert self_resp.json()["code"] == "SELF_DEACTIVATION_FORBIDDEN"

    missing_resp = client.patch(
        f"/api/v1/users/{uuid.uuid4()}/status",
        headers=headers,
        json={"is_active": False},
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == "USER_NOT_FOUND"


# ---------------------------------------------------------------------------
# KAN-195: Role assignment and validation
# ---------------------------------------------------------------------------
def test_manager_can_assign_approved_roles_and_cannot_remove_own_manager_role(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    desk = seeded_staff_users["front_desk"]
    headers = _auth_header(client, manager.username)

    update_resp = client.put(
        f"/api/v1/users/{desk.user_id}/roles",
        headers=headers,
        json={"roles": ["FRONT_DESK", "TECHNICIAN"]},
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["roles"] == ["FRONT_DESK", "TECHNICIAN"]

    self_demote = client.put(
        f"/api/v1/users/{manager.user_id}/roles",
        headers=headers,
        json={"roles": ["FRONT_DESK"]},
    )
    assert self_demote.status_code == 422
    assert self_demote.json()["code"] == "SELF_ROLE_LOCKOUT_FORBIDDEN"

    missing_resp = client.put(
        f"/api/v1/users/{uuid.uuid4()}/roles",
        headers=headers,
        json={"roles": ["TECHNICIAN"]},
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == "USER_NOT_FOUND"


# ---------------------------------------------------------------------------
# KAN-196: Prevent unauthorized role and user administration
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("non_manager_username", ["tech.user", "desk.user"])
def test_non_manager_and_unauthenticated_cannot_administer_users_or_roles(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
    non_manager_username: str,
) -> None:
    target = seeded_staff_users["front_desk"]
    non_manager_headers = _auth_header(client, non_manager_username)

    requests_to_check = [
        ("GET", "/api/v1/users/roles", None),
        ("GET", "/api/v1/users", None),
        ("GET", f"/api/v1/users/{target.user_id}", None),
        (
            "POST",
            "/api/v1/users",
            {
                "full_name": "Unauthorized Attempt",
                "email": "unauth@silverline.example.com",
                "username": "unauth.user",
                "password": "ValidPassword123",
                "roles": ["TECHNICIAN"],
            },
        ),
        ("PATCH", f"/api/v1/users/{target.user_id}/status", {"is_active": False}),
        ("PUT", f"/api/v1/users/{target.user_id}/roles", {"roles": ["MANAGER"]}),
    ]

    for method, path, payload in requests_to_check:
        unauth_resp = client.request(method, path, json=payload)
        assert unauth_resp.status_code == 401

        forbidden_resp = client.request(method, path, headers=non_manager_headers, json=payload)
        assert forbidden_resp.status_code == 403
        assert forbidden_resp.json()["code"] == "INSUFFICIENT_PERMISSIONS"

    # Confirm zero side effects occurred.
    unchanged = staff_user_repo.get_by_id(target.user_id)
    assert unchanged is not None
    assert unchanged.is_active is True
    assert unchanged.roles == (StaffRole.FRONT_DESK,)
    assert staff_user_repo.get_by_username("unauth.user") is None
