"""Tests for M5-03 Technician Availability Management (KAN-285, KAN-307..KAN-311)."""

import uuid

import pytest
from fastapi.testclient import TestClient

from app.models.domain import technician_availability as availability_table
from app.repositories.staff_users import InMemoryAuditLogRepository, StaffUserRecord
from tests.conftest import TEST_STAFF_PASSWORD


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_technician(
    client: TestClient,
    manager_headers: dict[str, str],
    tech_user: StaffUserRecord,
) -> str:
    resp = client.post(
        "/api/v1/technicians",
        headers=manager_headers,
        json={"user_id": str(tech_user.user_id)},
    )
    assert resp.status_code == 201
    return str(resp.json()["technician_id"])


def test_availability_table_matches_approved_baseline_columns() -> None:
    assert set(availability_table.c.keys()) == {
        "availability_id",
        "technician_id",
        "day_of_week",
        "start_time",
        "end_time",
        "effective_from",
        "effective_to",
    }


def test_create_list_filter_update_and_delete_availability(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_id = _create_technician(client, headers, seeded_staff_users["technician"])

    # Morning shift on Monday (0)
    morning = client.post(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        json={
            "day_of_week": 0,
            "start_time": "08:30:00",
            "end_time": "12:00:00",
            "effective_from": "2026-01-01",
            "effective_to": "2026-12-31",
        },
    )
    assert morning.status_code == 201
    morning_id = morning.json()["availability_id"]

    # Back-to-back afternoon shift on Monday (0) is allowed
    afternoon = client.post(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        json={
            "day_of_week": 0,
            "start_time": "12:00:00",
            "end_time": "17:00:00",
            "effective_from": "2026-01-01",
        },
    )
    assert afternoon.status_code == 201
    assert afternoon.json()["effective_to"] is None

    # List & filter
    listed = client.get(f"/api/v1/technicians/{tech_id}/availability", headers=headers)
    assert listed.status_code == 200
    assert len(listed.json()) == 2

    active_2027 = client.get(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        params={"day_of_week": 0, "active_on": "2027-02-01"},
    )
    assert active_2027.status_code == 200
    assert len(active_2027.json()) == 1
    assert active_2027.json()[0]["availability_id"] == afternoon.json()["availability_id"]

    # Detail
    detail = client.get(
        f"/api/v1/technicians/{tech_id}/availability/{morning_id}",
        headers=headers,
    )
    assert detail.status_code == 200
    assert detail.json()["start_time"] == "08:30:00"

    # Update morning window end time to 11:30:00
    updated = client.patch(
        f"/api/v1/technicians/{tech_id}/availability/{morning_id}",
        headers=headers,
        json={"end_time": "11:30:00"},
    )
    assert updated.status_code == 200
    assert updated.json()["end_time"] == "11:30:00"

    # Empty update rejected
    empty_upd = client.patch(
        f"/api/v1/technicians/{tech_id}/availability/{morning_id}",
        headers=headers,
        json={},
    )
    assert empty_upd.status_code == 422
    assert empty_upd.json()["code"] == "EMPTY_UPDATE"

    # Delete window
    deleted = client.delete(
        f"/api/v1/technicians/{tech_id}/availability/{morning_id}",
        headers=headers,
    )
    assert deleted.status_code == 204
    missing = client.get(
        f"/api/v1/technicians/{tech_id}/availability/{morning_id}",
        headers=headers,
    )
    assert missing.status_code == 404
    assert missing.json()["code"] == "AVAILABILITY_NOT_FOUND"

    assert len(audit_log_repo.list_entries(entity_type="technician_availability")) == 4


def test_overlapping_and_invalid_windows_rejected(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_id = _create_technician(client, headers, seeded_staff_users["technician"])

    # Invalid day_of_week, time range, and date range
    for bad_payload in (
        {
            "day_of_week": 7,
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "effective_from": "2026-01-01",
        },
        {
            "day_of_week": 1,
            "start_time": "17:00:00",
            "end_time": "09:00:00",
            "effective_from": "2026-01-01",
        },
        {
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "09:00:00",
            "effective_from": "2026-01-01",
        },
        {
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "effective_from": "2026-06-01",
            "effective_to": "2026-05-01",
        },
    ):
        resp = client.post(
            f"/api/v1/technicians/{tech_id}/availability",
            headers=headers,
            json=bad_payload,
        )
        assert resp.status_code == 422

    # Base open-ended window on Tuesday (1)
    base = client.post(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        json={
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "13:00:00",
            "effective_from": "2026-02-01",
        },
    )
    assert base.status_code == 201

    # Overlapping time & date -> 409
    overlap = client.post(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        json={
            "day_of_week": 1,
            "start_time": "12:00:00",
            "end_time": "16:00:00",
            "effective_from": "2026-03-01",
            "effective_to": "2026-04-01",
        },
    )
    assert overlap.status_code == 409
    assert overlap.json()["code"] == "OVERLAPPING_AVAILABILITY"

    # Same overlapping time BEFORE effective_from (Jan 2026) is allowed!
    non_overlap_date = client.post(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        json={
            "day_of_week": 1,
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "effective_from": "2026-01-01",
            "effective_to": "2026-01-31",
        },
    )
    assert non_overlap_date.status_code == 201

    # Missing technician -> 404
    missing_tech = client.post(
        f"/api/v1/technicians/{uuid.uuid4()}/availability",
        headers=headers,
        json={
            "day_of_week": 2,
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "effective_from": "2026-01-01",
        },
    )
    assert missing_tech.status_code == 404
    assert missing_tech.json()["code"] == "TECHNICIAN_NOT_FOUND"


def test_check_availability_window_including_back_to_back_and_unavailable_day(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    headers = _auth_header(client, "manager.user")
    tech_id = _create_technician(client, headers, seeded_staff_users["technician"])

    # Monday = 2026-01-05 (weekday() == 0); Tuesday = 2026-01-06 (unavailable)
    client.post(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        json={
            "day_of_week": 0,
            "start_time": "09:00:00",
            "end_time": "12:00:00",
            "effective_from": "2026-01-01",
        },
    )
    client.post(
        f"/api/v1/technicians/{tech_id}/availability",
        headers=headers,
        json={
            "day_of_week": 0,
            "start_time": "12:00:00",
            "end_time": "17:00:00",
            "effective_from": "2026-01-01",
        },
    )

    covered = client.get(
        f"/api/v1/technicians/{tech_id}/availability/check",
        headers=headers,
        params={"target_date": "2026-01-05", "start_time": "10:00:00", "end_time": "15:00:00"},
    )
    assert covered.status_code == 200
    assert covered.json()["is_available"] is True
    assert len(covered.json()["matching_windows"]) == 2

    outside = client.get(
        f"/api/v1/technicians/{tech_id}/availability/check",
        headers=headers,
        params={"target_date": "2026-01-05", "start_time": "08:00:00", "end_time": "10:00:00"},
    )
    assert outside.status_code == 200
    assert outside.json()["is_available"] is False

    unavailable_day = client.get(
        f"/api/v1/technicians/{tech_id}/availability/check",
        headers=headers,
        params={"target_date": "2026-01-06", "start_time": "09:00:00", "end_time": "10:00:00"},
    )
    assert unavailable_day.status_code == 200
    assert unavailable_day.json()["is_available"] is False
    assert unavailable_day.json()["matching_windows"] == []

    bad_range = client.get(
        f"/api/v1/technicians/{tech_id}/availability/check",
        headers=headers,
        params={"target_date": "2026-01-05", "start_time": "15:00:00", "end_time": "10:00:00"},
    )
    assert bad_range.status_code == 422
    assert bad_range.json()["code"] == "INVALID_TIME_RANGE"


@pytest.mark.parametrize("username", ["tech.user", "desk.user"])
def test_availability_endpoints_require_manager_authorization(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    username: str,
) -> None:
    tech_id = uuid.uuid4()
    assert client.get(f"/api/v1/technicians/{tech_id}/availability").status_code == 401

    headers = _auth_header(client, username)
    assert (
        client.get(f"/api/v1/technicians/{tech_id}/availability", headers=headers).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/technicians/{tech_id}/availability",
            headers=headers,
            json={
                "day_of_week": 0,
                "start_time": "09:00:00",
                "end_time": "17:00:00",
                "effective_from": "2026-01-01",
            },
        ).status_code
        == 403
    )
