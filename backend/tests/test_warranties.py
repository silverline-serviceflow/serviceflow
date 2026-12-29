"""Tests for M5-08 Warranties Management (KAN-324)."""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_audit_log_repository,
    get_warranty_repository,
    get_warranty_target_gateway,
)
from app.core.exceptions import BusinessRuleError
from app.models.domain import warranty as warranty_table
from app.models.service_job import JobStatus
from app.repositories.staff_users import InMemoryAuditLogRepository, StaffUserRecord
from app.repositories.warranties import (
    InMemoryWarrantyRepository,
    InMemoryWarrantyTargetGateway,
    WarrantyRecord,
    WarrantyStatus,
    WarrantyType,
)
from app.services.warranties import WarrantyService
from tests.conftest import (
    JOB_STATUS_PATHS,
    REQUESTS,
    TEST_STAFF_PASSWORD,
    change_status,
    new_customer,
    prepare_to_close,
)


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_warranty_table_matches_approved_baseline_columns() -> None:
    assert set(warranty_table.c.keys()) == {
        "warranty_id",
        "device_id",
        "service_job_id",
        "warranty_type",
        "warranty_start",
        "warranty_end",
        "terms",
        "warranty_status",
        "created_at",
    }


def test_warranty_authorization_rules(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    warranty_target_gateway: InMemoryWarrantyTargetGateway,
) -> None:
    device_id = uuid.uuid4()
    job_id = uuid.uuid4()
    warranty_id = uuid.uuid4()
    warranty_target_gateway.seed_device(device_id)
    warranty_target_gateway.seed_job(job_id, JobStatus.COMPLETED)

    payload = {
        "device_id": str(device_id),
        "service_job_id": str(job_id),
        "warranty_type": "REPAIR",
        "warranty_start": "2026-06-01",
        "warranty_end": "2026-12-01",
        "terms": "Parts and labour covered.",
    }

    assert client.post("/api/v1/warranties", json=payload).status_code == 401
    assert client.get("/api/v1/warranties").status_code == 401
    assert client.get(f"/api/v1/warranties/{warranty_id}").status_code == 401
    assert client.get(f"/api/v1/warranties/{warranty_id}/check").status_code == 401
    assert client.patch(f"/api/v1/warranties/{warranty_id}", json={"terms": "x"}).status_code == 401
    assert client.get(f"/api/v1/service-jobs/{job_id}/warranties").status_code == 401
    assert client.get(f"/api/v1/devices/{device_id}/warranties").status_code == 401

    tech_headers = _auth_header(client, "tech.user")
    assert client.post("/api/v1/warranties", headers=tech_headers, json=payload).status_code == 403
    assert client.get("/api/v1/warranties", headers=tech_headers).status_code == 403
    assert client.get(f"/api/v1/warranties/{warranty_id}", headers=tech_headers).status_code == 403
    assert (
        client.get(f"/api/v1/warranties/{warranty_id}/check", headers=tech_headers).status_code
        == 403
    )
    assert (
        client.patch(
            f"/api/v1/warranties/{warranty_id}",
            headers=tech_headers,
            json={"terms": "Updated"},
        ).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/service-jobs/{job_id}/warranties", headers=tech_headers).status_code
        == 403
    )
    assert (
        client.get(f"/api/v1/devices/{device_id}/warranties", headers=tech_headers).status_code
        == 403
    )

    desk_headers = _auth_header(client, "desk.user")
    created_by_desk = client.post("/api/v1/warranties", headers=desk_headers, json=payload)
    assert created_by_desk.status_code == 201
    created_id = created_by_desk.json()["warranty_id"]
    assert client.get("/api/v1/warranties", headers=desk_headers).status_code == 200
    assert client.get(f"/api/v1/warranties/{created_id}", headers=desk_headers).status_code == 200
    assert (
        client.get(f"/api/v1/warranties/{created_id}/check", headers=desk_headers).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/service-jobs/{job_id}/warranties", headers=desk_headers).status_code
        == 200
    )
    assert (
        client.get(f"/api/v1/devices/{device_id}/warranties", headers=desk_headers).status_code
        == 200
    )

    manager_headers = _auth_header(client, "manager.user")
    patched = client.patch(
        f"/api/v1/warranties/{created_id}",
        headers=manager_headers,
        json={"terms": "Updated by manager"},
    )
    assert patched.status_code == 200
    assert patched.json()["terms"] == "Updated by manager"


def test_warranty_lifecycle_targets_dates_and_check(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    warranty_target_gateway: InMemoryWarrantyTargetGateway,
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    device_id = uuid.uuid4()
    completed_job_id = uuid.uuid4()
    closed_job_id = uuid.uuid4()
    cancelled_job_id = uuid.uuid4()
    missing_id = uuid.uuid4()

    warranty_target_gateway.seed_device(device_id)
    warranty_target_gateway.seed_job(completed_job_id, JobStatus.COMPLETED)
    warranty_target_gateway.seed_job(closed_job_id, JobStatus.CLOSED)
    warranty_target_gateway.seed_job(cancelled_job_id, JobStatus.CANCELLED)

    # Reject missing both device_id and service_job_id
    no_target = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "warranty_type": "SERVICE",
            "warranty_start": "2026-06-01",
            "warranty_end": "2026-09-01",
        },
    )
    assert no_target.status_code == 422
    assert no_target.json()["code"] == "WARRANTY_TARGET_REQUIRED"

    # Reject invalid date range
    bad_dates = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "device_id": str(device_id),
            "warranty_type": "DEVICE",
            "warranty_start": "2026-09-01",
            "warranty_end": "2026-06-01",
        },
    )
    assert bad_dates.status_code == 422
    assert bad_dates.json()["code"] == "INVALID_DATE_RANGE"

    # Reject non-ACTIVE initial status
    bad_status = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "device_id": str(device_id),
            "warranty_type": "DEVICE",
            "warranty_start": "2026-06-01",
            "warranty_end": "2026-09-01",
            "warranty_status": "EXPIRED",
        },
    )
    assert bad_status.status_code == 422
    assert bad_status.json()["code"] == "INVALID_WARRANTY_STATUS"

    # Reject missing targets and cancelled job
    missing_device = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "device_id": str(missing_id),
            "warranty_type": "DEVICE",
            "warranty_start": "2026-06-01",
            "warranty_end": "2026-09-01",
        },
    )
    assert missing_device.status_code == 404
    assert missing_device.json()["code"] == "DEVICE_NOT_FOUND"

    missing_job = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "service_job_id": str(missing_id),
            "warranty_type": "REPAIR",
            "warranty_start": "2026-06-01",
            "warranty_end": "2026-09-01",
        },
    )
    assert missing_job.status_code == 404
    assert missing_job.json()["code"] == "SERVICE_JOB_NOT_FOUND"

    cancelled_job = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "service_job_id": str(cancelled_job_id),
            "warranty_type": "REPAIR",
            "warranty_start": "2026-06-01",
            "warranty_end": "2026-09-01",
        },
    )
    assert cancelled_job.status_code == 422
    assert cancelled_job.json()["code"] == "INVALID_JOB_STATUS"

    # Allow warranty creation on COMPLETED job (job-only)
    completed_warranty = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "service_job_id": str(completed_job_id),
            "warranty_type": "REPAIR",
            "warranty_start": "2026-06-01",
            "warranty_end": "2026-08-31",
            "terms": "90-day repair warranty.",
        },
    )
    assert completed_warranty.status_code == 201
    completed_wid = completed_warranty.json()["warranty_id"]
    assert completed_warranty.json()["device_id"] is None

    # Allow warranty creation on CLOSED job (after closure, per M4-07 agreement)
    closed_warranty = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "service_job_id": str(closed_job_id),
            "device_id": str(device_id),
            "warranty_type": "SERVICE",
            "warranty_start": "2026-06-10",
            "warranty_end": "2026-12-10",
        },
    )
    assert closed_warranty.status_code == 201
    closed_wid = closed_warranty.json()["warranty_id"]

    # Allow device-only warranty
    device_warranty = client.post(
        "/api/v1/warranties",
        headers=headers,
        json={
            "device_id": str(device_id),
            "warranty_type": "DEVICE",
            "warranty_start": "2026-01-01",
            "warranty_end": "2026-12-31",
        },
    )
    assert device_warranty.status_code == 201
    device_wid = device_warranty.json()["warranty_id"]
    assert device_warranty.json()["service_job_id"] is None

    # Validity checks
    inside = client.get(
        f"/api/v1/warranties/{completed_wid}/check",
        headers=headers,
        params={"on_date": "2026-07-15"},
    )
    assert inside.status_code == 200
    assert inside.json()["is_active"] is True

    outside = client.get(
        f"/api/v1/warranties/{completed_wid}/check",
        headers=headers,
        params={"on_date": "2026-09-01"},
    )
    assert outside.status_code == 200
    assert outside.json()["is_active"] is False

    # Listing & filters
    active_list = client.get(
        "/api/v1/warranties",
        headers=headers,
        params={"active_on": "2026-09-15"},
    )
    assert active_list.status_code == 200
    assert {item["warranty_id"] for item in active_list.json()} == {closed_wid, device_wid}

    job_list = client.get(f"/api/v1/service-jobs/{closed_job_id}/warranties", headers=headers)
    assert job_list.status_code == 200
    assert [item["warranty_id"] for item in job_list.json()] == [closed_wid]

    device_list = client.get(f"/api/v1/devices/{device_id}/warranties", headers=headers)
    assert device_list.status_code == 200
    assert {item["warranty_id"] for item in device_list.json()} == {closed_wid, device_wid}

    # Update validation
    empty_patch = client.patch(
        f"/api/v1/warranties/{completed_wid}",
        headers=headers,
        json={},
    )
    assert empty_patch.status_code == 422
    assert empty_patch.json()["code"] == "EMPTY_UPDATE"

    bad_range_patch = client.patch(
        f"/api/v1/warranties/{completed_wid}",
        headers=headers,
        json={"warranty_end": "2026-05-01"},
    )
    assert bad_range_patch.status_code == 422
    assert bad_range_patch.json()["code"] == "INVALID_DATE_RANGE"

    # Update terms and claim warranty
    updated = client.patch(
        f"/api/v1/warranties/{completed_wid}",
        headers=headers,
        json={"terms": "Screen replaced under claim.", "warranty_status": "CLAIMED"},
    )
    assert updated.status_code == 200
    assert updated.json()["warranty_status"] == "CLAIMED"
    assert updated.json()["terms"] == "Screen replaced under claim."

    claimed_check = client.get(
        f"/api/v1/warranties/{completed_wid}/check",
        headers=headers,
        params={"on_date": "2026-07-15"},
    )
    assert claimed_check.status_code == 200
    assert claimed_check.json()["is_active"] is False

    # Terminal warranty cannot be modified
    terminal_patch = client.patch(
        f"/api/v1/warranties/{completed_wid}",
        headers=headers,
        json={"terms": "Try again"},
    )
    assert terminal_patch.status_code == 422
    assert terminal_patch.json()["code"] == "INVALID_WARRANTY_STATUS"

    # Audit entries recorded (3 creates + 1 update)
    entries = audit_log_repo.list_entries(entity_type="warranty")
    assert len(entries) == 4
    actions = [entry.action_type for entry in entries]
    assert actions.count("WARRANTY_CREATED") == 3
    assert actions.count("WARRANTY_UPDATED") == 1


def test_concurrent_warranty_status_updates_allow_only_one(
    warranty_repo: InMemoryWarrantyRepository,
    warranty_target_gateway: InMemoryWarrantyTargetGateway,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    device_id = uuid.uuid4()
    warranty_target_gateway.seed_device(device_id)
    service = WarrantyService(
        warranty_repo=warranty_repo,
        target_gateway=warranty_target_gateway,
    )
    record = service.create_warranty(
        actor=manager,
        device_id=device_id,
        service_job_id=None,
        warranty_type=WarrantyType.DEVICE,
        warranty_start=date(2026, 6, 1),
        warranty_end=date(2026, 12, 31),
    )

    workers = 5
    barrier = threading.Barrier(workers)

    def _claim(idx: int) -> WarrantyRecord | BusinessRuleError:
        barrier.wait()
        target = WarrantyStatus.CLAIMED if idx % 2 == 0 else WarrantyStatus.VOID
        try:
            return service.update_warranty(
                actor=manager,
                warranty_id=record.warranty_id,
                update_warranty_status=True,
                warranty_status=target,
            )
        except BusinessRuleError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_claim, range(workers)))

    succeeded = [r for r in results if isinstance(r, WarrantyRecord)]
    rejected = [r for r in results if isinstance(r, BusinessRuleError)]
    assert len(succeeded) == 1
    assert len(rejected) == workers - 1
    assert all(exc.code == "INVALID_WARRANTY_STATUS" for exc in rejected)


# --- Live PostgreSQL 17 integration test (set RUN_DB_INTEGRATION_TESTS=1) ---


@pytest.mark.integration
def test_postgres_warranties_end_to_end(
    manager: TestClient,
    record_work: Callable[[str], None],
    engine: Engine,
) -> None:
    for dep in (
        get_warranty_repository,
        get_warranty_target_gateway,
        get_audit_log_repository,
    ):
        manager.app.dependency_overrides.pop(dep, None)

    customer_id = new_customer(manager, "0771122334")
    device_resp = manager.post(
        f"/api/v1/customers/{customer_id}/devices",
        json={
            "device_type": "MOBILE",
            "brand": "Samsung",
            "model": "Galaxy S24",
            "serial_imei": "IMEI-WARRANTY-001",
        },
    )
    assert device_resp.status_code == 201, device_resp.text
    device_id = device_resp.json()["device_id"]

    req_resp = manager.post(
        REQUESTS,
        json={
            "customer_id": customer_id,
            "device_id": device_id,
            "service_category": "MOBILE_REPAIR",
            "request_channel": "WALK_IN",
            "reported_issue": "Display flickering",
        },
    )
    assert req_resp.status_code == 201, req_resp.text
    job_resp = manager.post(
        f"{REQUESTS}/{req_resp.json()['request_id']}/jobs",
        json={"job_type": "MOBILE_REPAIR", "service_mode": "IN_STORE"},
    )
    assert job_resp.status_code == 201, job_resp.text
    job_id = job_resp.json()["job_id"]
    for step in JOB_STATUS_PATHS["CLOSED"]:
        if step == "COMPLETED":
            record_work(job_id)
        elif step == "CLOSED":
            prepare_to_close(manager, job_id)
        response = change_status(manager, job_id, step)
        assert response.status_code == 200, response.text

    # Register repair warranty on CLOSED job (proves warranty can follow closure)
    repair_resp = manager.post(
        "/api/v1/warranties",
        json={
            "device_id": device_id,
            "service_job_id": job_id,
            "warranty_type": "REPAIR",
            "warranty_start": "2026-06-01",
            "warranty_end": "2026-12-01",
            "terms": "6-month display replacement warranty.",
        },
    )
    assert repair_resp.status_code == 201, repair_resp.text
    repair_id = repair_resp.json()["warranty_id"]

    # Register device-only warranty
    device_w_resp = manager.post(
        "/api/v1/warranties",
        json={
            "device_id": device_id,
            "warranty_type": "DEVICE",
            "warranty_start": "2026-01-01",
            "warranty_end": "2027-01-01",
        },
    )
    assert device_w_resp.status_code == 201, device_w_resp.text
    device_w_id = device_w_resp.json()["warranty_id"]

    # Lookup endpoints
    job_list = manager.get(f"/api/v1/service-jobs/{job_id}/warranties")
    assert job_list.status_code == 200, job_list.text
    assert [w["warranty_id"] for w in job_list.json()] == [repair_id]

    device_list = manager.get(f"/api/v1/devices/{device_id}/warranties")
    assert device_list.status_code == 200, device_list.text
    assert {w["warranty_id"] for w in device_list.json()} == {repair_id, device_w_id}

    # Check active status on date
    check_active = manager.get(
        f"/api/v1/warranties/{repair_id}/check",
        params={"on_date": "2026-08-15"},
    )
    assert check_active.status_code == 200, check_active.text
    assert check_active.json()["is_active"] is True

    # Transition ACTIVE -> CLAIMED
    claim = manager.patch(
        f"/api/v1/warranties/{repair_id}",
        json={"warranty_status": "CLAIMED"},
    )
    assert claim.status_code == 200, claim.text
    assert claim.json()["warranty_status"] == "CLAIMED"

    blocked = manager.patch(
        f"/api/v1/warranties/{repair_id}",
        json={"terms": "Should be rejected"},
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "INVALID_WARRANTY_STATUS"

    with Session(engine) as session:
        stored_status = session.execute(
            text("SELECT warranty_status FROM warranty WHERE warranty_id = :wid"),
            {"wid": repair_id},
        ).scalar_one()
        assert stored_status == "CLAIMED"
