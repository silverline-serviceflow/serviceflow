"""Tests for M5-07 Service Job Payments (KAN-323)."""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.api.dependencies import (
    get_audit_log_repository,
    get_payment_job_gateway,
    get_payment_repository,
)
from app.core.exceptions import BusinessRuleError
from app.models.domain import payment as payment_table
from app.models.service_job import JobStatus
from app.repositories.payments import (
    InMemoryPaymentJobGateway,
    InMemoryPaymentRepository,
    PaymentMethod,
    PaymentRecord,
    PaymentStatus,
    get_completed_payment_total,
    is_job_fully_paid,
)
from app.repositories.staff_users import InMemoryAuditLogRepository, StaffUserRecord
from app.services.payments import PaymentService
from tests.conftest import TEST_STAFF_PASSWORD


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_payment_table_matches_approved_baseline_columns() -> None:
    assert set(payment_table.c.keys()) == {
        "payment_id",
        "job_id",
        "received_by_user_id",
        "amount",
        "payment_method",
        "payment_status",
        "transaction_reference",
        "paid_at",
        "created_at",
    }


def test_payment_authorization_rules(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    payment_job_gateway: InMemoryPaymentJobGateway,
) -> None:
    job_id = uuid.uuid4()
    payment_job_gateway.seed_job(job_id, JobStatus.COMPLETED, Decimal("5000.00"))
    body = {"job_id": str(job_id), "amount": "1000.00", "payment_method": "CASH"}

    assert client.post("/api/v1/payments", json=body).status_code == 401
    assert client.get("/api/v1/payments").status_code == 401
    assert client.get(f"/api/v1/service-jobs/{job_id}/payment-summary").status_code == 401

    tech_headers = _auth_header(client, "tech.user")
    assert client.post("/api/v1/payments", headers=tech_headers, json=body).status_code == 403
    assert client.get("/api/v1/payments", headers=tech_headers).status_code == 403
    assert (
        client.get(
            f"/api/v1/service-jobs/{job_id}/payment-summary", headers=tech_headers
        ).status_code
        == 403
    )

    desk_headers = _auth_header(client, "desk.user")
    assert client.post("/api/v1/payments", headers=desk_headers, json=body).status_code == 201
    assert client.get("/api/v1/payments", headers=desk_headers).status_code == 200


def test_partial_payments_overpayment_guard_free_job_and_status_lifecycle(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    payment_job_gateway: InMemoryPaymentJobGateway,
    audit_log_repo: InMemoryAuditLogRepository,
) -> None:
    headers = _auth_header(client, "manager.user")
    job_id = uuid.uuid4()
    free_job_id = uuid.uuid4()
    cancelled_job_id = uuid.uuid4()
    payment_job_gateway.seed_job(job_id, JobStatus.COMPLETED, Decimal("10000.00"))
    payment_job_gateway.seed_job(free_job_id, JobStatus.COMPLETED, Decimal("0.00"))
    payment_job_gateway.seed_job(cancelled_job_id, JobStatus.CANCELLED, Decimal("2000.00"))

    # Free / warranty job (final_cost = 0) is immediately fully paid without payment rows
    free_summary = client.get(
        f"/api/v1/service-jobs/{free_job_id}/payment-summary", headers=headers
    )
    assert free_summary.status_code == 200
    assert free_summary.json()["is_fully_paid"] is True
    assert free_summary.json()["total_completed_paid"] == "0.00"
    assert free_summary.json()["remaining_balance"] == "0.00"

    # Positive payment against free job rejected
    free_pay = client.post(
        "/api/v1/payments",
        headers=headers,
        json={"job_id": str(free_job_id), "amount": "100.00", "payment_method": "CASH"},
    )
    assert free_pay.status_code == 422
    assert free_pay.json()["code"] == "PAYMENT_EXCEEDS_FINAL_COST"

    # Cancelled job rejected
    cancelled_pay = client.post(
        "/api/v1/payments",
        headers=headers,
        json={"job_id": str(cancelled_job_id), "amount": "500.00", "payment_method": "CASH"},
    )
    assert cancelled_pay.status_code == 422
    assert cancelled_pay.json()["code"] == "INVALID_JOB_STATUS"

    # Partial payment #1 (COMPLETED: 4000)
    p1 = client.post(
        "/api/v1/payments",
        headers=headers,
        json={"job_id": str(job_id), "amount": "4000.00", "payment_method": "CASH"},
    )
    assert p1.status_code == 201
    assert p1.json()["paid_at"] is not None

    # PENDING payment (3000) must NOT count toward total_completed_paid
    p_pending = client.post(
        "/api/v1/payments",
        headers=headers,
        json={
            "job_id": str(job_id),
            "amount": "3000.00",
            "payment_method": "BANK_TRANSFER",
            "payment_status": "PENDING",
            "transaction_reference": "TXN-001",
        },
    )
    assert p_pending.status_code == 201
    pending_id = p_pending.json()["payment_id"]

    mid_summary = client.get(f"/api/v1/service-jobs/{job_id}/payment-summary", headers=headers)
    assert mid_summary.status_code == 200
    assert mid_summary.json()["total_completed_paid"] == "4000.00"
    assert mid_summary.json()["remaining_balance"] == "6000.00"
    assert mid_summary.json()["is_fully_paid"] is False

    # Overpayment (6500 > remaining 6000) rejected
    over = client.post(
        "/api/v1/payments",
        headers=headers,
        json={"job_id": str(job_id), "amount": "6500.00", "payment_method": "CARD"},
    )
    assert over.status_code == 422
    assert over.json()["code"] == "PAYMENT_EXCEEDS_FINAL_COST"

    # Complete pending payment (4000 + 3000 = 7000)
    p_done = client.patch(
        f"/api/v1/payments/{pending_id}/status",
        headers=headers,
        json={"payment_status": "COMPLETED"},
    )
    assert p_done.status_code == 200
    assert p_done.json()["paid_at"] is not None

    # Final balance payment (3000 -> total 10000 -> fully paid!)
    p_final = client.post(
        "/api/v1/payments",
        headers=headers,
        json={"job_id": str(job_id), "amount": "3000.00", "payment_method": "CARD"},
    )
    assert p_final.status_code == 201
    final_id = p_final.json()["payment_id"]

    full_summary = client.get(f"/api/v1/service-jobs/{job_id}/payment-summary", headers=headers)
    assert full_summary.json()["total_completed_paid"] == "10000.00"
    assert full_summary.json()["remaining_balance"] == "0.00"
    assert full_summary.json()["is_fully_paid"] is True

    # Refunding final payment reduces total_completed_paid and flips is_fully_paid back to False
    refund = client.patch(
        f"/api/v1/payments/{final_id}/status",
        headers=headers,
        json={"payment_status": "REFUNDED"},
    )
    assert refund.status_code == 200

    after_refund = client.get(f"/api/v1/service-jobs/{job_id}/payment-summary", headers=headers)
    assert after_refund.json()["total_completed_paid"] == "7000.00"
    assert after_refund.json()["is_fully_paid"] is False

    # Terminal REFUNDED payment cannot transition back to COMPLETED
    reopen = client.patch(
        f"/api/v1/payments/{final_id}/status",
        headers=headers,
        json={"payment_status": "COMPLETED"},
    )
    assert reopen.status_code == 422
    assert reopen.json()["code"] == "INVALID_PAYMENT_STATUS"
    assert len(audit_log_repo.list_entries(entity_type="payment")) == 5


def test_concurrent_payments_prevent_overpayment(
    payment_repo: InMemoryPaymentRepository,
    payment_job_gateway: InMemoryPaymentJobGateway,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    desk = seeded_staff_users["front_desk"]
    job_id = uuid.uuid4()
    payment_job_gateway.seed_job(job_id, JobStatus.COMPLETED, Decimal("5000.00"))

    workers = 4
    barrier = threading.Barrier(workers)

    def _pay(_: int) -> PaymentRecord | BusinessRuleError:
        # Separate PaymentService per request, matching FastAPI Depends(get_payment_service).
        service = PaymentService(payment_repo=payment_repo, job_gateway=payment_job_gateway)
        barrier.wait()
        try:
            return service.record_payment(
                actor=desk,
                job_id=job_id,
                amount=Decimal("5000.00"),
                payment_method=PaymentMethod.CARD,
                payment_status=PaymentStatus.COMPLETED,
            )
        except BusinessRuleError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_pay, range(workers)))

    paid = [r for r in results if isinstance(r, PaymentRecord)]
    rejected = [r for r in results if isinstance(r, BusinessRuleError)]
    assert len(paid) == 1
    assert len(rejected) == workers - 1
    assert all(e.code == "PAYMENT_EXCEEDS_FINAL_COST" for e in rejected)
    assert payment_repo.get_completed_total(job_id) == Decimal("5000.00")


def test_pending_to_completed_on_cancelled_job_rejected_and_concurrent_transitions_serialized(
    payment_repo: InMemoryPaymentRepository,
    payment_job_gateway: InMemoryPaymentJobGateway,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager = seeded_staff_users["manager"]
    job_id = uuid.uuid4()
    payment_job_gateway.seed_job(job_id, JobStatus.IN_PROGRESS, Decimal("3000.00"))
    svc = PaymentService(payment_repo=payment_repo, job_gateway=payment_job_gateway)

    pending = svc.record_payment(
        actor=manager,
        job_id=job_id,
        amount=Decimal("3000.00"),
        payment_method=PaymentMethod.BANK_TRANSFER,
        payment_status=PaymentStatus.PENDING,
    )
    # Job is later cancelled -> completing the pending payment must be rejected.
    payment_job_gateway.seed_job(job_id, JobStatus.CANCELLED, Decimal("3000.00"))
    with pytest.raises(BusinessRuleError) as exc_info:
        svc.update_payment_status(
            actor=manager,
            payment_id=pending.payment_id,
            payment_status=PaymentStatus.COMPLETED,
        )
    assert exc_info.value.code == "INVALID_JOB_STATUS"

    # Race 4 concurrent transitions across separate PaymentService instances on a valid job.
    active_job = uuid.uuid4()
    payment_job_gateway.seed_job(active_job, JobStatus.COMPLETED, Decimal("2000.00"))
    pending_2 = svc.record_payment(
        actor=manager,
        job_id=active_job,
        amount=Decimal("2000.00"),
        payment_method=PaymentMethod.CARD,
        payment_status=PaymentStatus.PENDING,
    )
    barrier = threading.Barrier(4)

    def _transition(target: PaymentStatus) -> PaymentRecord | BusinessRuleError:
        req_service = PaymentService(payment_repo=payment_repo, job_gateway=payment_job_gateway)
        barrier.wait()
        try:
            return req_service.update_payment_status(
                actor=manager,
                payment_id=pending_2.payment_id,
                payment_status=target,
            )
        except BusinessRuleError as exc:
            return exc

    targets = [
        PaymentStatus.COMPLETED,
        PaymentStatus.COMPLETED,
        PaymentStatus.VOID,
        PaymentStatus.FAILED,
    ]
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_transition, targets))

    succeeded = [r for r in results if isinstance(r, PaymentRecord)]
    errors = [r for r in results if isinstance(r, BusinessRuleError)]
    assert len(succeeded) == 1
    assert len(errors) == 3
    assert all(e.code == "INVALID_PAYMENT_STATUS" for e in errors)


# --- Live PostgreSQL 17 integration test (set RUN_DB_INTEGRATION_TESTS=1) ---


@pytest.mark.integration
def test_postgres_payments_and_m407_helper_functions(
    manager: TestClient,
    new_job: Callable[..., str],
    engine: Engine,
) -> None:
    for dep in (
        get_payment_repository,
        get_payment_job_gateway,
        get_audit_log_repository,
    ):
        manager.app.dependency_overrides.pop(dep, None)

    job_id = new_job("COMPLETED")
    with Session(engine) as session:
        session.execute(
            text("UPDATE service_job SET final_cost = 7500.00 WHERE job_id = :jid"),
            {"jid": uuid.UUID(job_id)},
        )
        session.commit()

    p1 = manager.post(
        "/api/v1/payments",
        json={"job_id": job_id, "amount": "2500.00", "payment_method": "CASH"},
    )
    assert p1.status_code == 201, p1.text

    p_pending = manager.post(
        "/api/v1/payments",
        json={
            "job_id": job_id,
            "amount": "5000.00",
            "payment_method": "BANK_TRANSFER",
            "payment_status": "PENDING",
        },
    )
    assert p_pending.status_code == 201, p_pending.text

    with Session(engine) as session:
        assert get_completed_payment_total(session, uuid.UUID(job_id)) == Decimal("2500.00")
        assert is_job_fully_paid(session, uuid.UUID(job_id), Decimal("7500.00")) is False
        assert is_job_fully_paid(session, uuid.UUID(job_id), Decimal("0.00")) is True

    p2 = manager.patch(
        f"/api/v1/payments/{p_pending.json()['payment_id']}/status",
        json={"payment_status": "COMPLETED"},
    )
    assert p2.status_code == 200, p2.text

    with Session(engine) as session:
        assert get_completed_payment_total(session, uuid.UUID(job_id)) == Decimal("7500.00")
        assert is_job_fully_paid(session, uuid.UUID(job_id), Decimal("7500.00")) is True
