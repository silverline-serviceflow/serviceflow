"""Tests for M5-02 Technician Skills Management (KAN-284, KAN-312..KAN-316)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.core.rbac import StaffRole
from app.core.security import hash_password
from app.models.domain import skill as skill_table
from app.models.domain import technician_skill as technician_skill_table
from app.repositories.skills import ProficiencyLevel
from app.repositories.staff_users import (
    InMemoryAuditLogRepository,
    InMemoryStaffUserRepository,
    StaffUserRecord,
)
from tests.conftest import TEST_STAFF_PASSWORD


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _make_tech(
    client: TestClient,
    manager_headers: dict[str, str],
    staff_user_repo: InMemoryStaffUserRepository,
    *,
    username: str,
    full_name: str,
    email: str,
    employment_status: str = "ACTIVE",
) -> dict[str, object]:
    user = staff_user_repo.create(
        full_name=full_name,
        email=email,
        username=username,
        password_hash=hash_password(TEST_STAFF_PASSWORD),
        phone="+94770001122",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    resp = client.post(
        "/api/v1/technicians",
        headers=manager_headers,
        json={"user_id": str(user.user_id), "employment_status": employment_status},
    )
    assert resp.status_code == 201
    return resp.json()


def test_skill_tables_match_approved_baseline_columns() -> None:
    assert set(skill_table.c.keys()) == {"skill_id", "skill_name", "description"}
    assert set(technician_skill_table.c.keys()) == {
        "technician_id",
        "skill_id",
        "proficiency_level",
    }
    assert {lvl.value for lvl in ProficiencyLevel} == {
        "BEGINNER",
        "INTERMEDIATE",
        "ADVANCED",
        "EXPERT",
    }


def test_skill_catalogue_crud_and_duplicate_rejection(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")

    created = client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_name": "  Mobile Display Repair  ", "description": "  LCD/OLED swaps  "},
    )
    assert created.status_code == 201
    skill_data = created.json()
    assert skill_data["skill_name"] == "Mobile Display Repair"
    assert skill_data["description"] == "LCD/OLED swaps"

    dup = client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_name": "mobile display repair"},
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "DUPLICATE_SKILL_NAME"

    second = client.post(
        "/api/v1/skills",
        headers=headers,
        json={"skill_name": "DTV Installation"},
    )
    assert second.status_code == 201

    listing = client.get(
        "/api/v1/skills",
        headers=headers,
        params={"page": 1, "page_size": 10, "sort_by": "skill_name", "sort_order": "asc"},
    )
    assert listing.status_code == 200
    assert listing.json()["total"] == 2
    assert [s["skill_name"] for s in listing.json()["items"]] == [
        "DTV Installation",
        "Mobile Display Repair",
    ]

    searched = client.get("/api/v1/skills", headers=headers, params={"search": "oled"})
    assert searched.status_code == 200
    assert searched.json()["total"] == 1

    bad_sort = client.get("/api/v1/skills", headers=headers, params={"sort_by": "description"})
    assert bad_sort.status_code == 400
    assert bad_sort.json()["code"] == "INVALID_SORT_FIELD"

    detail = client.get(f"/api/v1/skills/{skill_data['skill_id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["skill_name"] == "Mobile Display Repair"

    missing = client.get(f"/api/v1/skills/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "SKILL_NOT_FOUND"

    updated = client.patch(
        f"/api/v1/skills/{skill_data['skill_id']}",
        headers=headers,
        json={"skill_name": "Mobile Screen Repair", "description": None},
    )
    assert updated.status_code == 200
    assert updated.json()["skill_name"] == "Mobile Screen Repair"
    assert updated.json()["description"] is None

    dup_update = client.patch(
        f"/api/v1/skills/{skill_data['skill_id']}",
        headers=headers,
        json={"skill_name": "dtv installation"},
    )
    assert dup_update.status_code == 409
    assert dup_update.json()["code"] == "DUPLICATE_SKILL_NAME"

    empty_update = client.patch(
        f"/api/v1/skills/{skill_data['skill_id']}",
        headers=headers,
        json={},
    )
    assert empty_update.status_code == 422
    assert empty_update.json()["code"] == "EMPTY_UPDATE"

    assert len(audit_log_repo.list_entries(entity_type="skill")) == 3


def test_many_to_many_technician_skill_associations_and_suitability_lookup(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_1 = _make_tech(
        client,
        headers,
        staff_user_repo,
        username="t.active",
        full_name="Active Tech",
        email="active.t@silverline.example.com",
        employment_status="ACTIVE",
    )
    tech_2 = _make_tech(
        client,
        headers,
        staff_user_repo,
        username="t.leave",
        full_name="On Leave Tech",
        email="leave.t@silverline.example.com",
        employment_status="ON_LEAVE",
    )
    s_mobile = client.post(
        "/api/v1/skills", headers=headers, json={"skill_name": "Mobile Battery Repair"}
    ).json()
    s_dtv = client.post(
        "/api/v1/skills", headers=headers, json={"skill_name": "4G Router Repair"}
    ).json()

    # Tech 1 has two skills; Tech 2 shares s_mobile.
    a1 = client.post(
        f"/api/v1/technicians/{tech_1['technician_id']}/skills",
        headers=headers,
        json={"skill_id": s_mobile["skill_id"], "proficiency_level": "EXPERT"},
    )
    a2 = client.post(
        f"/api/v1/technicians/{tech_1['technician_id']}/skills",
        headers=headers,
        json={"skill_id": s_dtv["skill_id"], "proficiency_level": "BEGINNER"},
    )
    a3 = client.post(
        f"/api/v1/technicians/{tech_2['technician_id']}/skills",
        headers=headers,
        json={"skill_id": s_mobile["skill_id"], "proficiency_level": "ADVANCED"},
    )
    assert a1.status_code == 201
    assert a2.status_code == 201
    assert a3.status_code == 201

    tech1_skills = client.get(
        f"/api/v1/technicians/{tech_1['technician_id']}/skills",
        headers=headers,
    )
    assert tech1_skills.status_code == 200
    assert [item["skill_name"] for item in tech1_skills.json()] == [
        "4G Router Repair",
        "Mobile Battery Repair",
    ]

    # Suitability lookup defaults to ACTIVE technicians only.
    active_holders = client.get(
        f"/api/v1/skills/{s_mobile['skill_id']}/technicians",
        headers=headers,
    )
    assert active_holders.status_code == 200
    assert [t["technician_id"] for t in active_holders.json()] == [tech_1["technician_id"]]

    all_holders = client.get(
        f"/api/v1/skills/{s_mobile['skill_id']}/technicians",
        headers=headers,
        params={"active_only": False},
    )
    assert all_holders.status_code == 200
    assert len(all_holders.json()) == 2

    # Update proficiency level.
    updated = client.patch(
        f"/api/v1/technicians/{tech_1['technician_id']}/skills/{s_dtv['skill_id']}",
        headers=headers,
        json={"proficiency_level": "ADVANCED"},
    )
    assert updated.status_code == 200
    assert updated.json()["proficiency_level"] == "ADVANCED"

    # Remove association.
    removed = client.delete(
        f"/api/v1/technicians/{tech_1['technician_id']}/skills/{s_dtv['skill_id']}",
        headers=headers,
    )
    assert removed.status_code == 204
    after = client.get(
        f"/api/v1/technicians/{tech_1['technician_id']}/skills",
        headers=headers,
    )
    assert len(after.json()) == 1

    # Removing again returns 404.
    missing_remove = client.delete(
        f"/api/v1/technicians/{tech_1['technician_id']}/skills/{s_dtv['skill_id']}",
        headers=headers,
    )
    assert missing_remove.status_code == 404
    assert missing_remove.json()["code"] == "TECHNICIAN_SKILL_NOT_FOUND"

    assert len(audit_log_repo.list_entries(entity_type="technician_skill")) == 5


def test_duplicate_and_invalid_skill_associations_rejected(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech = _make_tech(
        client,
        headers,
        staff_user_repo,
        username="t.dup",
        full_name="Dup Tech",
        email="dup.t@silverline.example.com",
    )
    skill = client.post(
        "/api/v1/skills", headers=headers, json={"skill_name": "DTV Alignment"}
    ).json()

    first = client.post(
        f"/api/v1/technicians/{tech['technician_id']}/skills",
        headers=headers,
        json={"skill_id": skill["skill_id"], "proficiency_level": "INTERMEDIATE"},
    )
    assert first.status_code == 201

    dup = client.post(
        f"/api/v1/technicians/{tech['technician_id']}/skills",
        headers=headers,
        json={"skill_id": skill["skill_id"], "proficiency_level": "EXPERT"},
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "DUPLICATE_TECHNICIAN_SKILL"

    bad_tech = client.post(
        f"/api/v1/technicians/{uuid.uuid4()}/skills",
        headers=headers,
        json={"skill_id": skill["skill_id"]},
    )
    assert bad_tech.status_code == 404
    assert bad_tech.json()["code"] == "TECHNICIAN_NOT_FOUND"

    bad_skill = client.post(
        f"/api/v1/technicians/{tech['technician_id']}/skills",
        headers=headers,
        json={"skill_id": str(uuid.uuid4())},
    )
    assert bad_skill.status_code == 404
    assert bad_skill.json()["code"] == "SKILL_NOT_FOUND"

    bad_level = client.post(
        f"/api/v1/technicians/{tech['technician_id']}/skills",
        headers=headers,
        json={"skill_id": skill["skill_id"], "proficiency_level": "MASTER"},
    )
    assert bad_level.status_code == 422
    assert bad_level.json()["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("username", ["tech.user", "desk.user"])
def test_skill_endpoints_require_manager_authorization(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    username: str,
) -> None:
    assert client.get("/api/v1/skills").status_code == 401
    assert client.post("/api/v1/skills", json={"skill_name": "Unauthorized"}).status_code == 401

    headers = _auth_header(client, username)
    assert client.get("/api/v1/skills", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/v1/skills",
            headers=headers,
            json={"skill_name": "Denied Skill"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/technicians/{uuid.uuid4()}/skills",
            headers=headers,
            json={"skill_id": str(uuid.uuid4())},
        ).status_code
        == 403
    )
