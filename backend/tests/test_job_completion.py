"""Completion, final cost, handover and closing tests (M4-07). See README for PostgreSQL."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Table, insert, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.rbac import StaffRole
from app.models.domain import (
    part,
    part_issue,
    part_issue_item,
    part_request,
    part_request_item,
    payment,
    stock_location,
    stock_movement,
)
from app.models.security import AuditLog
from app.repositories.service_job import ServiceJobRepository
from tests.conftest import JOBS, USER_ID, change_status, sign_in

HANDOVER = {"received_by_name": "Nimal Perera", "outcome": "RESOLVED"}


def set_cost(client: TestClient, job_id: object, cost: object):
    return client.put(f"{JOBS}/{job_id}/final-cost", json={"final_cost": cost})


def hand_over(client: TestClient, job_id: object, **fields: object):
    return client.post(f"{JOBS}/{job_id}/handover", json=HANDOVER | fields)


def outcome(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


@pytest.fixture()
def pay(engine: Engine) -> Callable[..., None]:
    """Record a payment. M5 owns the payment API."""

    def _pay(job_id: str, amount: str, status: str = "COMPLETED") -> None:
        with engine.begin() as connection:
            connection.execute(
                insert(payment).values(
                    job_id=job_id,
                    received_by_user_id=USER_ID,
                    amount=amount,
                    payment_method="CASH",
                    payment_status=status,
                )
            )

    return _pay


@pytest.fixture()
def issue_part(engine: Engine) -> Iterator[Callable[[str, str], UUID]]:
    """Issue three units of a part for a job. M6 owns the parts API."""

    def _issue(job_id: str, technician_id: str) -> UUID:
        with engine.begin() as connection:

            def add(table: Table, **values: object) -> UUID:
                key = next(iter(table.primary_key))
                return connection.scalar(insert(table).values(values).returning(key))

            part_id = add(
                part, sku="LCD-1", part_name="Display", unit_of_measure="PCS", reorder_level=0
            )
            shop_id = add(stock_location, location_name="Shop", location_type="SHOP")
            request_id = add(
                part_request,
                job_id=job_id,
                requested_by_technician_id=technician_id,
                request_status="APPROVED",
            )
            request_item_id = add(
                part_request_item,
                part_request_id=request_id,
                part_id=part_id,
                requested_quantity=3,
                approved_quantity=3,
                item_status="APPROVED",
            )
            issue_id = add(
                part_issue,
                part_request_id=request_id,
                issued_to_technician_id=technician_id,
                source_location_id=shop_id,
                issued_by_user_id=USER_ID,
            )
            return add(
                part_issue_item,
                part_issue_id=issue_id,
                request_item_id=request_item_id,
                issued_quantity=3,
            )

    yield _issue
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE part, stock_location CASCADE"))


# --- Authorization and validation (no database needed) ---


def test_only_authorized_staff_have_access(client: TestClient) -> None:
    job_id = uuid4()
    url = f"{JOBS}/{job_id}/handover"
    assert set_cost(client, job_id, 0).status_code == 401
    assert hand_over(client, job_id).status_code == 401
    assert client.get(url).status_code == 401
    sign_in(client, StaffRole.FRONT_DESK)
    assert set_cost(client, job_id, 0).status_code == 403
    sign_in(client, StaffRole.TECHNICIAN)
    assert set_cost(client, job_id, 0).status_code == 403
    assert hand_over(client, job_id).status_code == 403
    assert client.get(url).status_code == 403


@pytest.mark.parametrize("cost", [None, -1, "1.005", "NaN", "10000000000.00"])
def test_final_cost_is_validated(client: TestClient, cost: object) -> None:
    sign_in(client, StaffRole.MANAGER)
    assert outcome(set_cost(client, uuid4(), cost)) == (422, "VALIDATION_ERROR")


@pytest.mark.parametrize(
    "fields",
    [
        {"received_by_name": " "},
        {"received_by_name": "x" * 151},
        {"outcome": "MAYBE"},
        {"note": "x" * 1001},
        # Set by the server, never by the caller.
        {"recorded_by_user_id": str(uuid4())},
        {"handed_over_at": "2026-01-01T00:00:00Z"},
    ],
)
def test_handover_is_validated(client: TestClient, fields: dict) -> None:
    sign_in(client, StaffRole.FRONT_DESK)
    assert outcome(hand_over(client, uuid4(), **fields)) == (422, "VALIDATION_ERROR")


# --- Behaviour against PostgreSQL ---


def test_work_must_be_recorded_before_completion(
    manager: TestClient, new_job: Callable[..., str], assign: Callable[..., str]
) -> None:
    job_id = new_job("IN_PROGRESS", ready=False)
    assign(job_id)
    sign_in(manager, StaffRole.TECHNICIAN)
    url = f"{JOBS}/{job_id}/diagnosis"
    assert outcome(change_status(manager, job_id, "COMPLETED")) == (422, "WORK_NOT_RECORDED")
    # Findings alone do not say what was done.
    assert manager.post(url, json={"findings": "Cracked display"}).status_code == 201
    assert outcome(change_status(manager, job_id, "COMPLETED")) == (422, "WORK_NOT_RECORDED")
    body = {"findings": "Cracked display", "work_performed": "Fitted new display"}
    assert manager.post(url, json=body).status_code == 201
    assert change_status(manager, job_id, "COMPLETED").status_code == 200


def test_job_closes_when_everything_is_settled(
    manager: TestClient, new_job: Callable[..., str], pay: Callable[..., None]
) -> None:
    job_id = new_job("COMPLETED", ready=False)

    def blocked() -> str:
        response = change_status(manager, job_id, "CLOSED")
        assert outcome(response) == (422, "JOB_NOT_READY_TO_CLOSE")
        assert manager.get(f"{JOBS}/{job_id}").json()["current_status"] == "COMPLETED"
        return response.json()["detail"]

    assert blocked() == (
        "This job cannot be closed: the final cost is not set; the handover is not recorded."
    )
    assert set_cost(manager, job_id, "1500.00").json()["final_cost"] == "1500.00"
    assert hand_over(manager, job_id).status_code == 201
    assert blocked() == "This job cannot be closed: 1500.00 is still unpaid."
    # Only completed payments count, and paying in parts is allowed.
    for status in ("PENDING", "FAILED", "REFUNDED", "VOID"):
        pay(job_id, "1500.00", status)
    pay(job_id, "1000.00")
    pay(new_job(), "5000.00")
    assert blocked() == "This job cannot be closed: 500.00 is still unpaid."
    pay(job_id, "500.00")
    assert change_status(manager, job_id, "CLOSED").json()["current_status"] == "CLOSED"


def test_manager_can_lower_the_cost_to_close(
    manager: TestClient, new_job: Callable[..., str], pay: Callable[..., None], engine: Engine
) -> None:
    job_id = new_job("COMPLETED", ready=False)
    assert hand_over(manager, job_id).status_code == 201
    pay(job_id, "1000.00")
    for cost in ("1500.00", "1500.00", "1000.00"):
        assert set_cost(manager, job_id, cost).status_code == 200
    assert change_status(manager, job_id, "CLOSED").status_code == 200

    query = (
        select(AuditLog.actor_user_id, AuditLog.old_values, AuditLog.new_values)
        .where(AuditLog.entity_id == UUID(job_id))
        .order_by(AuditLog.created_at)
    )
    with engine.connect() as connection:
        changes = [tuple(row) for row in connection.execute(query)]
    # Repeating the same amount is not a change.
    assert changes == [
        (USER_ID, {"final_cost": None}, {"final_cost": "1500.00"}),
        (USER_ID, {"final_cost": "1500.00"}, {"final_cost": "1000.00"}),
    ]


def test_issued_parts_must_be_reconciled_before_closing(
    manager: TestClient,
    new_job: Callable[..., str],
    assign: Callable[..., str],
    issue_part: Callable[[str, str], UUID],
) -> None:
    job_id = new_job("COMPLETED")
    issue_item_id = issue_part(job_id, assign(job_id))

    def write_off(quantity: int) -> None:
        body = {
            "issue_item_id": str(issue_item_id),
            "adjustment_quantity": quantity,
            "discrepancy_type": "LOST",
            "reason": "Missing after the repair",
        }
        response = manager.post("/api/v1/parts-reconciliation/discrepancies", json=body)
        assert response.status_code == 201, response.text

    blocked = (409, "JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS")
    assert outcome(change_status(manager, job_id, "CLOSED")) == blocked
    write_off(2)
    assert outcome(change_status(manager, job_id, "CLOSED")) == blocked
    assert manager.get(f"{JOBS}/{job_id}").json()["current_status"] == "COMPLETED"
    # Parts on one job do not hold up another.
    assert change_status(manager, new_job("COMPLETED"), "CLOSED").status_code == 200
    write_off(1)
    assert change_status(manager, job_id, "CLOSED").json()["current_status"] == "CLOSED"


def test_changing_a_job_does_not_block_its_stock_movements(
    new_job: Callable[..., str],
    assign: Callable[..., str],
    issue_part: Callable[[str, str], UUID],
    engine: Engine,
) -> None:
    """Parts are locked before their job is referenced, so blocking here would deadlock closing."""
    job_id = new_job("COMPLETED")
    issue_item_id = issue_part(job_id, assign(job_id))
    with Session(engine) as closing, engine.begin() as returning:
        ServiceJobRepository(closing).get_for_update(UUID(job_id))
        returning.execute(text("SET LOCAL lock_timeout = '2s'"))
        returning.execute(
            insert(stock_movement).values(
                part_id=select(part.c.part_id).scalar_subquery(),
                from_location_id=select(stock_location.c.stock_location_id).scalar_subquery(),
                related_job_id=job_id,
                issue_item_id=issue_item_id,
                performed_by_user_id=USER_ID,
                movement_type="ADJUSTMENT",
                quantity=1,
            )
        )


def test_front_desk_records_one_handover(manager: TestClient, new_job: Callable[..., str]) -> None:
    job_id = new_job("COMPLETED", ready=False)
    url = f"{JOBS}/{job_id}/handover"
    sign_in(manager, StaffRole.FRONT_DESK)
    assert outcome(manager.get(url)) == (404, "HANDOVER_NOT_FOUND")
    response = hand_over(manager, job_id, outcome="NOT_RESOLVED", note=" Returned unrepaired ")
    assert response.status_code == 201, response.text
    handover = response.json()
    assert (handover["job_id"], handover["recorded_by_user_id"]) == (job_id, str(USER_ID))
    assert (handover["received_by_name"], handover["outcome"], handover["note"]) == (
        "Nimal Perera",
        "NOT_RESOLVED",
        "Returned unrepaired",
    )
    assert outcome(hand_over(manager, job_id)) == (409, "HANDOVER_ALREADY_RECORDED")
    assert manager.get(url).json() == handover


def test_simultaneous_handovers_record_one(
    manager: TestClient, new_job: Callable[..., str]
) -> None:
    job_id = new_job("COMPLETED", ready=False)
    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(lambda _: hand_over(manager, job_id).status_code, range(5)))
    assert sorted(codes) == [201, 409, 409, 409, 409]


@pytest.mark.parametrize("status", ["IN_PROGRESS", "CANCELLED", "CLOSED"])
def test_details_change_only_while_completed(
    manager: TestClient, new_job: Callable[..., str], status: str
) -> None:
    job_id = new_job(status)
    assert outcome(set_cost(manager, job_id, 5)) == (422, "JOB_NOT_COMPLETED")
    assert outcome(hand_over(manager, job_id)) == (422, "JOB_NOT_COMPLETED")


def test_unknown_job_returns_404(manager: TestClient) -> None:
    for response in (
        set_cost(manager, uuid4(), 0),
        hand_over(manager, uuid4()),
        manager.get(f"{JOBS}/{uuid4()}/handover"),
    ):
        assert outcome(response) == (404, "SERVICE_JOB_NOT_FOUND")
