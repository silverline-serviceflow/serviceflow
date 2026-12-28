"""Tests for M5-03 Technician Availability Management (KAN-285, KAN-307..KAN-311)."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, time
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.core.exceptions import ConflictError, NotFoundError
from app.models.domain import technician_availability as availability_table
from app.repositories.availability import (
    AvailabilityRecord,
    InMemoryAvailabilityRepository,
    SqlAlchemyAvailabilityRepository,
    availability_windows_overlap,
)
from app.repositories.staff_users import (
    InMemoryAuditLogRepository,
    InMemoryStaffUserRepository,
    StaffUserRecord,
)
from app.repositories.technicians import InMemoryTechnicianRepository
from app.services.availability import AvailabilityService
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


def test_concurrent_overlapping_creates_allow_only_one(
    staff_user_repo: InMemoryStaffUserRepository,
    technician_repo: InMemoryTechnicianRepository,
    availability_repo: InMemoryAvailabilityRepository,
    audit_log_repo: InMemoryAuditLogRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    tech = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    service = AvailabilityService(
        availability_repo=availability_repo,
        technician_repo=technician_repo,
        audit_repo=audit_log_repo,
    )

    worker_count = 5
    barrier = threading.Barrier(worker_count)

    def _create_overlapping(_: int) -> AvailabilityRecord | ConflictError:
        barrier.wait()
        try:
            return service.create_availability(
                actor=manager,
                technician_id=tech.technician_id,
                day_of_week=0,
                start_time=time(9, 0),
                end_time=time(13, 0),
                effective_from=date(2026, 1, 1),
                effective_to=date(2026, 12, 31),
            )
        except ConflictError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        results = list(pool.map(_create_overlapping, range(worker_count)))

    created = [r for r in results if isinstance(r, AvailabilityRecord)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(created) == 1
    assert len(conflicts) == worker_count - 1
    assert all(exc.code == "OVERLAPPING_AVAILABILITY" for exc in conflicts)
    assert len(availability_repo.list_for_technician(tech.technician_id)) == 1
    assert len(audit_log_repo.list_entries(entity_type="technician_availability")) == 1


def test_concurrent_overlapping_creates_different_technicians_both_succeed(
    technician_repo: InMemoryTechnicianRepository,
    availability_repo: InMemoryAvailabilityRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    tech_a = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    tech_b = technician_repo.create(
        user_id=seeded_staff_users["front_desk"].user_id,
        employee_code="TECH-002",
    )
    service = AvailabilityService(
        availability_repo=availability_repo,
        technician_repo=technician_repo,
    )

    barrier = threading.Barrier(2)

    def _create_for(tech_id: uuid.UUID) -> AvailabilityRecord:
        barrier.wait()
        return service.create_availability(
            actor=manager,
            technician_id=tech_id,
            day_of_week=1,
            start_time=time(9, 0),
            end_time=time(17, 0),
            effective_from=date(2026, 1, 1),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        created = list(pool.map(_create_for, [tech_a.technician_id, tech_b.technician_id]))

    assert len(created) == 2
    assert len(availability_repo.list_for_technician(tech_a.technician_id)) == 1
    assert len(availability_repo.list_for_technician(tech_b.technician_id)) == 1


def test_concurrent_overlapping_updates_allow_only_one(
    technician_repo: InMemoryTechnicianRepository,
    availability_repo: InMemoryAvailabilityRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    tech = technician_repo.create(
        user_id=seeded_staff_users["technician"].user_id,
        employee_code="TECH-001",
    )
    service = AvailabilityService(
        availability_repo=availability_repo,
        technician_repo=technician_repo,
    )

    morning = service.create_availability(
        actor=manager,
        technician_id=tech.technician_id,
        day_of_week=2,
        start_time=time(8, 0),
        end_time=time(10, 0),
        effective_from=date(2026, 1, 1),
    )
    afternoon = service.create_availability(
        actor=manager,
        technician_id=tech.technician_id,
        day_of_week=2,
        start_time=time(14, 0),
        end_time=time(16, 0),
        effective_from=date(2026, 1, 1),
    )

    barrier = threading.Barrier(2)

    def _expand(target: tuple[uuid.UUID, time | None, time | None]) -> Any:
        availability_id, new_start, new_end = target
        barrier.wait()
        try:
            return service.update_availability(
                actor=manager,
                technician_id=tech.technician_id,
                availability_id=availability_id,
                update_start_time=new_start is not None,
                start_time=new_start,
                update_end_time=new_end is not None,
                end_time=new_end,
            )
        except ConflictError as exc:
            return exc

    tasks = [
        (morning.availability_id, None, time(13, 0)),
        (afternoon.availability_id, time(11, 0), None),
    ]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_expand, tasks))

    updated = [r for r in results if isinstance(r, AvailabilityRecord)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(updated) == 1
    assert len(conflicts) == 1
    assert conflicts[0].code == "OVERLAPPING_AVAILABILITY"

    stored = availability_repo.list_for_technician(tech.technician_id, day_of_week=2)
    assert len(stored) == 2
    assert not availability_windows_overlap(
        day_a=stored[0].day_of_week,
        start_a=stored[0].start_time,
        end_a=stored[0].end_time,
        eff_from_a=stored[0].effective_from,
        eff_to_a=stored[0].effective_to,
        day_b=stored[1].day_of_week,
        start_b=stored[1].start_time,
        end_b=stored[1].end_time,
        eff_from_b=stored[1].effective_from,
        eff_to_b=stored[1].effective_to,
    )


class _FakeMappingsResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def all(self) -> list[dict[str, Any]]:
        return self._rows

    def one(self) -> dict[str, Any]:
        return self._rows[0]

    def first(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None


class _FakeResult:
    def __init__(
        self,
        *,
        scalar: Any = None,
        rows: list[dict[str, Any]] | None = None,
    ) -> None:
        self._scalar = scalar
        self._rows = rows or []

    def scalar_one_or_none(self) -> Any:
        return self._scalar

    def mappings(self) -> _FakeMappingsResult:
        return _FakeMappingsResult(self._rows)


class _RecordingFakeSession:
    """Minimal unit-test double verifying SQL lock ordering and transaction boundaries."""

    def __init__(self, responses: list[_FakeResult]) -> None:
        self._responses = list(responses)
        self.sql_log: list[str] = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, stmt: Any) -> _FakeResult:
        compiled = str(stmt.compile(dialect=postgresql.dialect()))
        self.sql_log.append(compiled)
        return self._responses.pop(0)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def test_sqlalchemy_create_locks_technician_before_overlap_check_and_rolls_back() -> None:
    tech_id = uuid.uuid4()
    new_id = uuid.uuid4()
    created_row = {
        "availability_id": new_id,
        "technician_id": tech_id,
        "day_of_week": 0,
        "start_time": time(9, 0),
        "end_time": time(12, 0),
        "effective_from": date(2026, 1, 1),
        "effective_to": None,
    }

    # Success path: FOR UPDATE lock -> overlap SELECT -> INSERT RETURNING -> commit
    ok_session = _RecordingFakeSession(
        [
            _FakeResult(scalar=tech_id),
            _FakeResult(rows=[]),
            _FakeResult(rows=[created_row]),
        ]
    )
    ok_repo = SqlAlchemyAvailabilityRepository(ok_session)  # type: ignore[arg-type]
    record = ok_repo.create(
        technician_id=tech_id,
        day_of_week=0,
        start_time=time(9, 0),
        end_time=time(12, 0),
        effective_from=date(2026, 1, 1),
    )
    assert record.availability_id == new_id
    assert ok_session.commits == 1
    assert ok_session.rollbacks == 0
    assert len(ok_session.sql_log) == 3
    assert "FROM technician" in ok_session.sql_log[0]
    assert "FOR UPDATE" in ok_session.sql_log[0]
    assert "FROM technician_availability" in ok_session.sql_log[1]
    assert ok_session.sql_log[2].startswith("INSERT INTO technician_availability")

    # Overlap path: FOR UPDATE lock -> overlap SELECT sees conflict -> rollback, no INSERT
    conflict_session = _RecordingFakeSession(
        [
            _FakeResult(scalar=tech_id),
            _FakeResult(rows=[created_row]),
        ]
    )
    conflict_repo = SqlAlchemyAvailabilityRepository(conflict_session)  # type: ignore[arg-type]
    with pytest.raises(ConflictError) as exc_info:
        conflict_repo.create(
            technician_id=tech_id,
            day_of_week=0,
            start_time=time(11, 0),
            end_time=time(14, 0),
            effective_from=date(2026, 1, 1),
        )
    assert exc_info.value.code == "OVERLAPPING_AVAILABILITY"
    assert conflict_session.commits == 0
    assert conflict_session.rollbacks == 1
    assert len(conflict_session.sql_log) == 2
    assert "FOR UPDATE" in conflict_session.sql_log[0]

    # Missing technician path: FOR UPDATE returns None -> rollback, NotFoundError
    missing_session = _RecordingFakeSession([_FakeResult(scalar=None)])
    missing_repo = SqlAlchemyAvailabilityRepository(missing_session)  # type: ignore[arg-type]
    with pytest.raises(NotFoundError) as nf_info:
        missing_repo.create(
            technician_id=tech_id,
            day_of_week=0,
            start_time=time(9, 0),
            end_time=time(12, 0),
            effective_from=date(2026, 1, 1),
        )
    assert nf_info.value.code == "TECHNICIAN_NOT_FOUND"
    assert missing_session.commits == 0
    assert missing_session.rollbacks == 1


def test_sqlalchemy_update_locks_technician_before_overlap_check_and_rolls_back() -> None:
    tech_id = uuid.uuid4()
    other_tech_id = uuid.uuid4()
    win_a_id = uuid.uuid4()
    win_b_id = uuid.uuid4()
    win_a = {
        "availability_id": win_a_id,
        "technician_id": tech_id,
        "day_of_week": 0,
        "start_time": time(8, 0),
        "end_time": time(10, 0),
        "effective_from": date(2026, 1, 1),
        "effective_to": None,
    }
    win_b = {
        "availability_id": win_b_id,
        "technician_id": tech_id,
        "day_of_week": 0,
        "start_time": time(12, 0),
        "end_time": time(16, 0),
        "effective_from": date(2026, 1, 1),
        "effective_to": None,
    }

    # Conflict path: FOR UPDATE -> verify owner -> sibling SELECT -> rollback, no UPDATE
    conflict_session = _RecordingFakeSession(
        [
            _FakeResult(scalar=tech_id),
            _FakeResult(scalar=tech_id),
            _FakeResult(rows=[win_a, win_b]),
        ]
    )
    conflict_repo = SqlAlchemyAvailabilityRepository(conflict_session)  # type: ignore[arg-type]
    with pytest.raises(ConflictError) as exc_info:
        conflict_repo.update(
            win_a_id,
            technician_id=tech_id,
            day_of_week=0,
            start_time=time(8, 0),
            end_time=time(13, 0),
            effective_from=date(2026, 1, 1),
            effective_to=None,
        )
    assert exc_info.value.code == "OVERLAPPING_AVAILABILITY"
    assert conflict_session.commits == 0
    assert conflict_session.rollbacks == 1
    assert len(conflict_session.sql_log) == 3
    assert "FOR UPDATE" in conflict_session.sql_log[0]
    assert "FROM technician" in conflict_session.sql_log[0]

    # Success with technician_id=None: lookup owner -> FOR UPDATE -> verify -> siblings -> UPDATE
    updated_win_a = {**win_a, "end_time": time(11, 30)}
    ok_session = _RecordingFakeSession(
        [
            _FakeResult(scalar=tech_id),
            _FakeResult(scalar=tech_id),
            _FakeResult(scalar=tech_id),
            _FakeResult(rows=[win_a, win_b]),
            _FakeResult(rows=[updated_win_a]),
        ]
    )
    ok_repo = SqlAlchemyAvailabilityRepository(ok_session)  # type: ignore[arg-type]
    updated = ok_repo.update(
        win_a_id,
        day_of_week=0,
        start_time=time(8, 0),
        end_time=time(11, 30),
        effective_from=date(2026, 1, 1),
        effective_to=None,
    )
    assert updated is not None
    assert updated.end_time == time(11, 30)
    assert ok_session.commits == 1
    assert ok_session.rollbacks == 0
    assert "FOR UPDATE" in ok_session.sql_log[1]
    assert ok_session.sql_log[4].startswith("UPDATE technician_availability")

    # Wrong owner path: FOR UPDATE -> verify owner mismatch -> rollback, return None
    wrong_owner_session = _RecordingFakeSession(
        [
            _FakeResult(scalar=other_tech_id),
            _FakeResult(scalar=tech_id),
        ]
    )
    wrong_owner_repo = SqlAlchemyAvailabilityRepository(wrong_owner_session)  # type: ignore[arg-type]
    assert (
        wrong_owner_repo.update(
            win_a_id,
            technician_id=other_tech_id,
            day_of_week=0,
            start_time=time(8, 0),
            end_time=time(9, 0),
            effective_from=date(2026, 1, 1),
            effective_to=None,
        )
        is None
    )
    assert wrong_owner_session.commits == 0
    assert wrong_owner_session.rollbacks == 1
