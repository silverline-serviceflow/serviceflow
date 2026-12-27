"""Tests for M5-01 Technician Profile Management (KAN-283, KAN-317..KAN-322)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.rbac import StaffRole
from app.core.security import hash_password
from app.models.domain import technician as technician_table
from app.repositories.staff_users import (
    InMemoryAuditLogRepository,
    InMemoryStaffUserRepository,
    StaffUserRecord,
)
from app.repositories.technicians import EmploymentStatus
from tests.conftest import TEST_STAFF_PASSWORD


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_staff_tech(
    staff_user_repo: InMemoryStaffUserRepository,
    *,
    username: str,
    full_name: str,
    email: str,
    roles: list[StaffRole] | None = None,
    is_active: bool = True,
) -> StaffUserRecord:
    return staff_user_repo.create(
        full_name=full_name,
        email=email,
        username=username,
        password_hash=hash_password(TEST_STAFF_PASSWORD),
        phone="+94771112233",
        roles=roles or [StaffRole.TECHNICIAN],
        is_active=is_active,
    )


def test_technician_table_matches_approved_baseline_columns() -> None:
    assert set(technician_table.c.keys()) == {
        "technician_id",
        "user_id",
        "employee_code",
        "employment_status",
        "joined_at",
    }
    assert {s.value for s in EmploymentStatus} == {"ACTIVE", "INACTIVE", "ON_LEAVE"}


def test_manager_can_create_technician_profile_with_explicit_code(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_user = seeded_staff_users["technician"]

    resp = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={
            "user_id": str(tech_user.user_id),
            "employee_code": " emp-042 ",
            "employment_status": "ACTIVE",
            "joined_at": "2026-01-15",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["user_id"] == str(tech_user.user_id)
    assert body["employee_code"] == "EMP-042"
    assert body["employment_status"] == "ACTIVE"
    assert body["joined_at"] == "2026-01-15"
    assert body["full_name"] == tech_user.full_name
    assert body["username"] == tech_user.username
    assert body["email"] == tech_user.email
    assert body["user_is_active"] is True
    assert "password_hash" not in body

    entries = audit_log_repo.list_entries(entity_type="technician")
    assert len(entries) == 1
    assert entries[0].action_type == "TECHNICIAN_PROFILE_CREATED"


def test_manager_create_auto_generates_unique_employee_codes(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_1 = seeded_staff_users["technician"]
    tech_2 = _create_staff_tech(
        staff_user_repo,
        username="tech.two",
        full_name="Ruwan Perera",
        email="ruwan@silverline.example.com",
    )

    resp_1 = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(tech_1.user_id)},
    )
    resp_2 = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(tech_2.user_id)},
    )
    assert resp_1.status_code == 201
    assert resp_2.status_code == 201
    assert resp_1.json()["employee_code"] == "TECH-0001"
    assert resp_2.json()["employee_code"] == "TECH-0002"
    assert resp_1.json()["employment_status"] == "ACTIVE"


def test_duplicate_technician_profile_for_same_user_rejected(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_user = seeded_staff_users["technician"]

    first = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(tech_user.user_id), "employee_code": "TECH-10"},
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(tech_user.user_id), "employee_code": "TECH-11"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "DUPLICATE_TECHNICIAN_PROFILE"


def test_duplicate_employee_code_rejected_case_insensitively(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_1 = seeded_staff_users["technician"]
    tech_2 = _create_staff_tech(
        staff_user_repo,
        username="tech.dupcode",
        full_name="Saman Jayasinghe",
        email="saman@silverline.example.com",
    )

    first = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(tech_1.user_id), "employee_code": "TECH-99"},
    )
    assert first.status_code == 201

    dup = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(tech_2.user_id), "employee_code": "tech-99"},
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "DUPLICATE_EMPLOYEE_CODE"


def test_invalid_user_references_rejected(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    headers = _auth_header(client, "manager.user")

    missing = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(uuid.uuid4())},
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "USER_NOT_FOUND"

    inactive = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(seeded_staff_users["inactive"].user_id)},
    )
    assert inactive.status_code == 422
    assert inactive.json()["code"] == "INACTIVE_STAFF_USER"

    wrong_role = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(seeded_staff_users["front_desk"].user_id)},
    )
    assert wrong_role.status_code == 422
    assert wrong_role.json()["code"] == "USER_MISSING_TECHNICIAN_ROLE"


@pytest.mark.parametrize("bad_code", ["A", "bad code!", "TECH/01", "-LEADING", "X" * 21])
def test_invalid_employee_code_format_rejected(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    bad_code: str,
) -> None:
    headers = _auth_header(client, "manager.user")
    resp = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(seeded_staff_users["technician"].user_id), "employee_code": bad_code},
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_list_filter_sort_detail_and_update_technician(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_1 = seeded_staff_users["technician"]
    tech_2 = _create_staff_tech(
        staff_user_repo,
        username="nimal.tech",
        full_name="Nimal Wijesekara",
        email="nimal@silverline.example.com",
    )

    t1 = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={
            "user_id": str(tech_1.user_id),
            "employee_code": "TECH-002",
            "employment_status": "ACTIVE",
            "joined_at": "2025-11-01",
        },
    ).json()
    t2 = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={
            "user_id": str(tech_2.user_id),
            "employee_code": "TECH-001",
            "employment_status": "ON_LEAVE",
        },
    ).json()

    listing = client.get(
        "/api/v1/technicians",
        headers=headers,
        params={"page": 1, "page_size": 10, "sort_by": "employee_code", "sort_order": "asc"},
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 2
    assert [item["employee_code"] for item in listing.json()["items"]] == [
        "TECH-001",
        "TECH-002",
    ]

    filtered = client.get(
        "/api/v1/technicians",
        headers=headers,
        params={"employment_status": "ON_LEAVE", "search": "nimal"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["technician_id"] == t2["technician_id"]

    bad_sort = client.get(
        "/api/v1/technicians", headers=headers, params={"sort_by": "password_hash"}
    )
    assert bad_sort.status_code == 400
    assert bad_sort.json()["code"] == "INVALID_SORT_FIELD"

    detail = client.get(f"/api/v1/technicians/{t1['technician_id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["employee_code"] == "TECH-002"

    missing = client.get(f"/api/v1/technicians/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "TECHNICIAN_NOT_FOUND"

    # Update employment status, code, and clear joined_at.
    updated = client.patch(
        f"/api/v1/technicians/{t1['technician_id']}",
        headers=headers,
        json={"employee_code": "tech-010", "employment_status": "INACTIVE", "joined_at": None},
    )
    assert updated.status_code == 200
    assert updated.json()["employee_code"] == "TECH-010"
    assert updated.json()["employment_status"] == "INACTIVE"
    assert updated.json()["joined_at"] is None

    # Cannot reuse another technician's code on update.
    dup_update = client.patch(
        f"/api/v1/technicians/{t1['technician_id']}",
        headers=headers,
        json={"employee_code": "TECH-001"},
    )
    assert dup_update.status_code == 409
    assert dup_update.json()["code"] == "DUPLICATE_EMPLOYEE_CODE"

    # Empty update payload rejected.
    empty_update = client.patch(
        f"/api/v1/technicians/{t1['technician_id']}",
        headers=headers,
        json={},
    )
    assert empty_update.status_code == 422
    assert empty_update.json()["code"] == "EMPTY_UPDATE"

    # Invalid employment status rejected.
    bad_status = client.patch(
        f"/api/v1/technicians/{t1['technician_id']}",
        headers=headers,
        json={"employment_status": "TERMINATED"},
    )
    assert bad_status.status_code == 422
    assert bad_status.json()["code"] == "VALIDATION_ERROR"

    # Audit log contains both creates and the update.
    update_entries = [
        e
        for e in audit_log_repo.list_entries(entity_type="technician")
        if e.action_type == "TECHNICIAN_PROFILE_UPDATED"
    ]
    assert len(update_entries) == 1
    assert update_entries[0].old_values["employment_status"] == "ACTIVE"
    assert update_entries[0].new_values["employment_status"] == "INACTIVE"


def test_technician_endpoints_enforce_manager_rbac(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    tech_user = seeded_staff_users["technician"]
    # Unauthenticated -> 401
    assert client.get("/api/v1/technicians").status_code == 401
    assert (
        client.post("/api/v1/technicians", json={"user_id": str(tech_user.user_id)}).status_code
        == 401
    )

    # Technician & Front Desk -> 403
    for username in ("tech.user", "desk.user"):
        headers = _auth_header(client, username)
        assert client.get("/api/v1/technicians", headers=headers).status_code == 403
        assert (
            client.post(
                "/api/v1/technicians",
                headers=headers,
                json={"user_id": str(tech_user.user_id)},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/technicians/{uuid.uuid4()}",
                headers=headers,
                json={"employment_status": "ON_LEAVE"},
            ).status_code
            == 403
        )


def test_multi_role_manager_technician_can_have_own_profile(
    client: TestClient,
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    dual = _create_staff_tech(
        staff_user_repo,
        username="dual.lead",
        full_name="Dual Lead",
        email="dual@silverline.example.com",
        roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
    )
    headers = _auth_header(client, dual.username)
    resp = client.post(
        "/api/v1/technicians",
        headers=headers,
        json={"user_id": str(dual.user_id)},
    )
    assert resp.status_code == 201
    assert resp.json()["user_id"] == str(dual.user_id)
