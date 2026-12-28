"""End-to-end API and concurrency tests for M6-05 Manager parts issuing."""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, insert, select, update
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import (
    get_failed_login_tracker_dep,
    get_login_rate_limiter_dep,
    get_token_revocation_store_dep,
)
from app.core.config import Settings, get_settings
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import (
    InMemoryFailedLoginTracker,
    InMemoryLoginRateLimiter,
    InMemoryTokenRevocationStore,
    hash_password,
)
from app.db.base import Base
from app.db.session import get_db_session
from app.main import create_application
from app.models import domain  # noqa: F401
from app.models.domain import (
    customer,
    part_issue,
    service_job,
    service_request,
    stock_balance,
    stock_movement,
    technician,
    technician_assignment,
)
from app.models.security import AuditLog
from app.models.service_job import JobStatus
from app.repositories.parts import SqlAlchemyPartRepository
from app.repositories.sqlalchemy_security import (
    SqlAlchemyRoleRepository,
    SqlAlchemyStaffUserRepository,
)
from app.repositories.stock import (
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
)
from tests.conftest import TEST_JWT_SECRET, TEST_STAFF_PASSWORD


def _seed_factory(
    factory: sessionmaker[Session],
    *,
    opening_lnb: Decimal = Decimal("20.000"),
    opening_cable: Decimal = Decimal("50.000"),
) -> dict[str, object]:
    with factory() as session:
        role_repo = SqlAlchemyRoleRepository(session)
        for role_def in STANDARD_ROLE_DEFINITIONS:
            role_repo.ensure_role(role_def.role_name, role_def.description)

        user_repo = SqlAlchemyStaffUserRepository(session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)

        manager = user_repo.create(
            full_name="Amal Manager",
            email="manager@silverline.example.com",
            username="manager.user",
            password_hash=pw_hash,
            phone="+94770000401",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        manager2 = user_repo.create(
            full_name="Sunil Manager",
            email="manager2@silverline.example.com",
            username="manager2.user",
            password_hash=pw_hash,
            phone="+94770000402",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech1 = user_repo.create(
            full_name="Kasun Tech",
            email="tech1@silverline.example.com",
            username="tech1.user",
            password_hash=pw_hash,
            phone="+94770000403",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        front_desk = user_repo.create(
            full_name="Nimali Desk",
            email="desk@silverline.example.com",
            username="desk.user",
            password_hash=pw_hash,
            phone="+94770000404",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )

        tech1_id = uuid.uuid4()
        session.execute(
            insert(technician).values(
                technician_id=tech1_id,
                user_id=tech1.user_id,
                employee_code="TECH-501",
                employment_status="ACTIVE",
            )
        )

        cust_id = uuid.uuid4()
        session.execute(
            insert(customer).values(
                customer_id=cust_id,
                customer_code="CUST-5001",
                full_name="Gayan Perera",
                phone_primary="+94773334455",
            )
        )
        sr_id = uuid.uuid4()
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number="SR-2026-5001",
                customer_id=cust_id,
                created_by_user_id=front_desk.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="Dish repair",
                request_status="CONVERTED",
            )
        )
        job_id = uuid.uuid4()
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                job_id=job_id,
                job_number="JOB-2026-5001",
                request_id=sr_id,
                created_by_user_id=manager.user_id,
                job_type="DTV_REPAIR",
                service_mode="ON_SITE",
                priority="HIGH",
                current_status="IN_PROGRESS",
                received_at=now,
            )
        )
        session.execute(
            insert(technician_assignment).values(
                assignment_id=uuid.uuid4(),
                job_id=job_id,
                technician_id=tech1_id,
                assigned_by_user_id=manager.user_id,
                assignment_role="PRIMARY",
                assignment_status="ACTIVE",
                assigned_at=now,
            )
        )
        session.commit()

        part_repo = SqlAlchemyPartRepository(session)
        part_lnb = part_repo.create(
            sku="LNB-601",
            part_name="Ku-Band LNB",
            unit_of_measure="PCS",
            reorder_level=Decimal("3.000"),
        )
        part_cable = part_repo.create(
            sku="CBL-602",
            part_name="RG6 Coaxial Cable",
            unit_of_measure="MTR",
            reorder_level=Decimal("10.000"),
        )
        part_no_stock = part_repo.create(
            sku="NOS-603",
            part_name="Unstocked Bracket",
            unit_of_measure="PCS",
            reorder_level=Decimal("1.000"),
        )

        loc_repo = SqlAlchemyStockLocationRepository(session)
        bal_repo = SqlAlchemyStockBalanceRepository(session)
        shop = loc_repo.create(location_name="Common Shop Store")
        bal_repo.record_opening_stock(
            part_id=part_lnb.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=opening_lnb,
            performed_by_user_id=manager.user_id,
            reference_note="Opening LNB stock",
        )
        bal_repo.record_opening_stock(
            part_id=part_cable.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=opening_cable,
            performed_by_user_id=manager.user_id,
            reference_note="Opening cable stock",
        )

    return {
        "manager": manager,
        "manager2": manager2,
        "tech1": tech1,
        "front_desk": front_desk,
        "tech1_id": tech1_id,
        "job_id": job_id,
        "part_lnb": part_lnb,
        "part_cable": part_cable,
        "part_no_stock": part_no_stock,
        "shop": shop,
    }


def _make_app(factory: sessionmaker[Session]):
    settings = Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (M6-05 Issue Tests)",
        app_env="test",
        debug=False,
        database_url="postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
        cors_origins=["http://localhost:3000"],
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=30,
    )
    revocation_store = InMemoryTokenRevocationStore()
    rate_limiter = InMemoryLoginRateLimiter(max_attempts=200, max_ip_attempts=400)
    failed_tracker = InMemoryFailedLoginTracker(max_attempts=100)

    def _override_db() -> Iterator[Session]:
        with factory() as session:
            yield session

    app = create_application(settings=settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: rate_limiter
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: failed_tracker
    return app


@pytest.fixture()
def sqlite_session_factory() -> Iterator[sessionmaker[Session]]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
        dbapi_connection.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def seeded_env(sqlite_session_factory: sessionmaker[Session]) -> dict[str, object]:
    return _seed_factory(sqlite_session_factory)


@pytest.fixture()
def issue_client(
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> Iterator[TestClient]:
    app = _make_app(sqlite_session_factory)
    with TestClient(app) as client:
        yield client


@contextmanager
def _file_sqlite_issue_env(
    tmp_path: Path,
    *,
    db_name: str,
    opening_lnb: Decimal = Decimal("20.000"),
) -> Iterator[tuple[TestClient, sessionmaker[Session], dict[str, object]]]:
    db_file = tmp_path / db_name
    engine = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _configure_sqlite(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()
        dbapi_connection.create_function("gen_random_uuid", 0, lambda: uuid.uuid4().hex)

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    env = _seed_factory(factory, opening_lnb=opening_lnb)
    app = _make_app(factory)
    try:
        with TestClient(app) as client:
            yield client, factory, env
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _login_headers(client: TestClient, username: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _request_and_approve(
    client: TestClient,
    env: dict[str, object],
    *,
    items_payload: list[dict[str, object]],
    approve: bool = True,
) -> dict[str, object]:
    tech_headers = _login_headers(client, "tech1.user")
    create_resp = client.post(
        "/api/v1/part-requests",
        headers=tech_headers,
        json={"job_id": str(env["job_id"]), "items": items_payload},
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    if not approve:
        return created

    mgr_headers = _login_headers(client, "manager.user")
    review_resp = client.post(
        f"/api/v1/part-requests/{created['part_request_id']}/review",
        headers=mgr_headers,
        json={
            "review_note": "Approved for issue",
            "items": [
                {
                    "request_item_id": item["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": item["requested_quantity"],
                }
                for item in created["items"]
            ],
        },
    )
    assert review_resp.status_code == 200
    return review_resp.json()


def test_end_to_end_multi_batch_issue_summary_list_detail_and_balance_deduction(
    issue_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    mgr_headers = _login_headers(issue_client, "manager.user")
    part_lnb = seeded_env["part_lnb"]
    part_cable = seeded_env["part_cable"]
    shop = seeded_env["shop"]

    approved = _request_and_approve(
        issue_client,
        seeded_env,
        items_payload=[
            {"part_id": str(part_lnb.part_id), "requested_quantity": "5.000"},  # type: ignore[attr-defined]
            {"part_id": str(part_cable.part_id), "requested_quantity": "15.000"},  # type: ignore[attr-defined]
        ],
    )
    req_id = approved["part_request_id"]
    item_lnb = next(i for i in approved["items"] if i["sku"] == "LNB-601")  # type: ignore[union-attr]
    item_cable = next(i for i in approved["items"] if i["sku"] == "CBL-602")  # type: ignore[union-attr]

    # Check summary before issuing
    summary_before = issue_client.get(
        f"/api/v1/part-issues/requests/{req_id}/summary",
        headers=mgr_headers,
    )
    assert summary_before.status_code == 200
    assert summary_before.json()["is_eligible_for_issue"] is True
    assert summary_before.json()["issue_count"] == 0

    # Batch 1: partial LNB (2.000 of 5.000) + full cable (15.000)
    b1 = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req_id,
            "items": [
                {"request_item_id": item_lnb["request_item_id"], "issued_quantity": "2.000"},
                {"request_item_id": item_cable["request_item_id"], "issued_quantity": "15.000"},
            ],
            "notes": "First issue batch",
            "reference_code": "BATCH-001",
        },
    )
    assert b1.status_code == 201
    b1_body = b1.json()
    assert b1_body["source_location_id"] == str(shop.stock_location_id)  # type: ignore[attr-defined]
    assert b1_body["destination_location_id"] is None
    assert b1_body["issued_to_technician_id"] == str(seeded_env["tech1_id"])
    assert b1_body["issued_to_technician_employee_code"] == "TECH-501"
    assert b1_body["issued_by_user_id"] == str(seeded_env["manager"].user_id)  # type: ignore[attr-defined]
    assert b1_body["job_number"] == "JOB-2026-5001"

    # Batch 2: remaining LNB (3.000)
    b2 = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req_id,
            "items": [
                {"request_item_id": item_lnb["request_item_id"], "issued_quantity": "3.000"},
            ],
            "notes": "Second issue batch",
        },
    )
    assert b2.status_code == 201
    assert b2.json()["items"][0]["remaining_approved_quantity"] == "0.000"
    assert b2.json()["items"][0]["shop_balance_after"] == "15.000"

    # Verify M6-02 stock balance lookup reflects exact deductions (LNB 20->15, Cable 50->35)
    bal_lnb = issue_client.get(
        f"/api/v1/stock-balances/parts/{part_lnb.part_id}/locations/{shop.stock_location_id}",  # type: ignore[attr-defined]
        headers=mgr_headers,
    )
    assert bal_lnb.status_code == 200
    assert bal_lnb.json()["quantity_on_hand"] == "15.000"

    bal_cable = issue_client.get(
        f"/api/v1/stock-balances/parts/{part_cable.part_id}/locations/{shop.stock_location_id}",  # type: ignore[attr-defined]
        headers=mgr_headers,
    )
    assert bal_cable.status_code == 200
    assert bal_cable.json()["quantity_on_hand"] == "35.000"

    # List & detail endpoints
    list_resp = issue_client.get(
        f"/api/v1/part-issues?part_request_id={req_id}&job_id={seeded_env['job_id']}",
        headers=mgr_headers,
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 2

    detail_resp = issue_client.get(
        f"/api/v1/part-issues/{b1_body['part_issue_id']}",
        headers=mgr_headers,
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["part_issue_id"] == b1_body["part_issue_id"]

    # Missing issue -> 404
    assert (
        issue_client.get(f"/api/v1/part-issues/{uuid.uuid4()}", headers=mgr_headers).status_code
        == 404
    )


def test_authorization_and_validation_errors_via_api(
    issue_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    part_lnb = seeded_env["part_lnb"]
    part_no_stock = seeded_env["part_no_stock"]
    approved = _request_and_approve(
        issue_client,
        seeded_env,
        items_payload=[
            {"part_id": str(part_lnb.part_id), "requested_quantity": "25.000"},  # type: ignore[attr-defined]
            {"part_id": str(part_no_stock.part_id), "requested_quantity": "2.000"},  # type: ignore[attr-defined]
        ],
    )
    req_id = approved["part_request_id"]
    item_lnb = next(i for i in approved["items"] if i["sku"] == "LNB-601")  # type: ignore[union-attr]
    item_nos = next(i for i in approved["items"] if i["sku"] == "NOS-603")  # type: ignore[union-attr]

    sample_payload = {
        "part_request_id": req_id,
        "items": [{"request_item_id": item_lnb["request_item_id"], "issued_quantity": "1.000"}],
    }

    # Unauthenticated -> 401
    assert issue_client.post("/api/v1/part-issues", json=sample_payload).status_code == 401
    assert issue_client.get("/api/v1/part-issues").status_code == 401
    assert issue_client.get(f"/api/v1/part-issues/{uuid.uuid4()}").status_code == 401
    assert issue_client.get(f"/api/v1/part-issues/requests/{req_id}/summary").status_code == 401

    # Technician & Front Desk -> 403
    for username in ("tech1.user", "desk.user"):
        headers = _login_headers(issue_client, username)
        assert (
            issue_client.post(
                "/api/v1/part-issues", headers=headers, json=sample_payload
            ).status_code
            == 403
        )
        assert issue_client.get("/api/v1/part-issues", headers=headers).status_code == 403
        assert (
            issue_client.get(f"/api/v1/part-issues/{uuid.uuid4()}", headers=headers).status_code
            == 403
        )
        assert (
            issue_client.get(
                f"/api/v1/part-issues/requests/{req_id}/summary", headers=headers
            ).status_code
            == 403
        )

    mgr_headers = _login_headers(issue_client, "manager.user")

    # Unapproved PENDING request -> 422
    pending = _request_and_approve(
        issue_client,
        seeded_env,
        items_payload=[{"part_id": str(part_lnb.part_id), "requested_quantity": "1.000"}],  # type: ignore[attr-defined]
        approve=False,
    )
    r_pending = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": pending["part_request_id"],
            "items": [
                {
                    "request_item_id": pending["items"][0]["request_item_id"],  # type: ignore[index]
                    "issued_quantity": "1.000",
                }
            ],
        },
    )
    assert r_pending.status_code == 422
    assert r_pending.json()["code"] == "PART_REQUEST_NOT_APPROVED"

    # Invalid quantities (zero, negative, >3 decimals, NaN, bool)
    for bad_qty in ("0", "-1.000", "1.1234", "NaN", True):
        r_qty = issue_client.post(
            "/api/v1/part-issues",
            headers=mgr_headers,
            json={
                "part_request_id": req_id,
                "items": [
                    {"request_item_id": item_lnb["request_item_id"], "issued_quantity": bad_qty}
                ],
            },
        )
        assert r_qty.status_code == 422

    # Excess approved quantity (26 > 25)
    r_excess = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req_id,
            "items": [
                {"request_item_id": item_lnb["request_item_id"], "issued_quantity": "26.000"}
            ],
        },
    )
    assert r_excess.status_code == 422
    assert r_excess.json()["code"] == "ISSUED_QUANTITY_EXCEEDS_APPROVED"

    # Insufficient stock (25 approved, only 20 in SHOP)
    r_insuff = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req_id,
            "items": [
                {"request_item_id": item_lnb["request_item_id"], "issued_quantity": "25.000"}
            ],
        },
    )
    assert r_insuff.status_code == 422
    assert r_insuff.json()["code"] == "INSUFFICIENT_STOCK"

    # Missing opening stock balance -> 422 OPENING_STOCK_REQUIRED
    r_nos = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req_id,
            "items": [{"request_item_id": item_nos["request_item_id"], "issued_quantity": "1.000"}],
        },
    )
    assert r_nos.status_code == 422
    assert r_nos.json()["code"] == "OPENING_STOCK_REQUIRED"

    # Forged extra fields rejected (extra="forbid")
    r_forged = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            **sample_payload,
            "destination_location_id": str(seeded_env["shop"].stock_location_id),  # type: ignore[attr-defined]
        },
    )
    assert r_forged.status_code == 422


def test_concurrent_same_request_issue_prevents_over_issuing(tmp_path: Path) -> None:
    """Two Managers concurrently issuing full approved qty: strictly one 201 and one 409."""
    with _file_sqlite_issue_env(tmp_path, db_name="same_req_race.db") as (client, factory, env):
        approved = _request_and_approve(
            client,
            env,
            items_payload=[
                {"part_id": str(env["part_lnb"].part_id), "requested_quantity": "5.000"}  # type: ignore[attr-defined]
            ],
        )
        req_id = approved["part_request_id"]
        req_item_id = approved["items"][0]["request_item_id"]  # type: ignore[index]
        mgr1 = _login_headers(client, "manager.user")
        mgr2 = _login_headers(client, "manager2.user")

        payload = {
            "part_request_id": req_id,
            "items": [{"request_item_id": req_item_id, "issued_quantity": "5.000"}],
        }

        def _issue(headers: dict[str, str]):
            return client.post("/api/v1/part-issues", headers=headers, json=payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_issue, mgr1)
            f2 = pool.submit(_issue, mgr2)
            r1, r2 = f1.result(), f2.result()

        assert sorted([r1.status_code, r2.status_code]) == [201, 409]
        loser = r1 if r1.status_code == 409 else r2
        assert loser.json()["code"] == "NO_REMAINING_APPROVED_QUANTITY"

        with factory() as session:
            qty = session.execute(
                select(stock_balance.c.quantity_on_hand).where(
                    stock_balance.c.part_id == env["part_lnb"].part_id,  # type: ignore[attr-defined]
                )
            ).scalar_one()
            issues_count = session.execute(
                select(func.count()).select_from(part_issue)
            ).scalar_one()
            issue_mvs = session.execute(
                select(func.count())
                .select_from(stock_movement)
                .where(stock_movement.c.movement_type == "ISSUE")
            ).scalar_one()
            audits = session.execute(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action_type == "PART_ISSUED")
            ).scalar_one()

        assert Decimal(qty) == Decimal("15.000")
        assert issues_count == 1
        assert issue_mvs == 1
        assert audits == 1


def test_concurrent_cross_request_same_part_issue_never_causes_negative_stock(
    tmp_path: Path,
) -> None:
    """Two different approved requests (8.000 each) race on 10.000 SHOP stock: one 201, one 422."""
    with _file_sqlite_issue_env(
        tmp_path,
        db_name="cross_req_stock_race.db",
        opening_lnb=Decimal("10.000"),
    ) as (client, factory, env):
        part_lnb_id = str(env["part_lnb"].part_id)  # type: ignore[attr-defined]
        req1 = _request_and_approve(
            client, env, items_payload=[{"part_id": part_lnb_id, "requested_quantity": "8.000"}]
        )
        req2 = _request_and_approve(
            client, env, items_payload=[{"part_id": part_lnb_id, "requested_quantity": "8.000"}]
        )
        mgr1 = _login_headers(client, "manager.user")
        mgr2 = _login_headers(client, "manager2.user")

        p1 = {
            "part_request_id": req1["part_request_id"],
            "items": [
                {
                    "request_item_id": req1["items"][0]["request_item_id"],  # type: ignore[index]
                    "issued_quantity": "8.000",
                }
            ],
        }
        p2 = {
            "part_request_id": req2["part_request_id"],
            "items": [
                {
                    "request_item_id": req2["items"][0]["request_item_id"],  # type: ignore[index]
                    "issued_quantity": "8.000",
                }
            ],
        }

        def _issue(headers: dict[str, str], payload: dict[str, object]):
            return client.post("/api/v1/part-issues", headers=headers, json=payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_issue, mgr1, p1)
            f2 = pool.submit(_issue, mgr2, p2)
            r1, r2 = f1.result(), f2.result()

        assert sorted([r1.status_code, r2.status_code]) == [201, 422]
        loser = r1 if r1.status_code == 422 else r2
        assert loser.json()["code"] == "INSUFFICIENT_STOCK"

        with factory() as session:
            qty = session.execute(
                select(stock_balance.c.quantity_on_hand).where(
                    stock_balance.c.part_id == env["part_lnb"].part_id,  # type: ignore[attr-defined]
                )
            ).scalar_one()
        assert Decimal(qty) == Decimal("2.000")


def test_openapi_exposes_part_issue_endpoints(issue_client: TestClient) -> None:
    spec = issue_client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/api/v1/part-issues" in paths
    assert "post" in paths["/api/v1/part-issues"]
    assert "get" in paths["/api/v1/part-issues"]
    assert "/api/v1/part-issues/{part_issue_id}" in paths
    assert "get" in paths["/api/v1/part-issues/{part_issue_id}"]
    assert "/api/v1/part-issues/requests/{part_request_id}/summary" in paths
    assert "get" in paths["/api/v1/part-issues/requests/{part_request_id}/summary"]


@pytest.mark.parametrize(
    "eligible_status",
    [JobStatus.ASSIGNED, JobStatus.IN_PROGRESS, JobStatus.ON_HOLD],
)
def test_api_post_part_issues_succeeds_for_eligible_job_statuses(
    issue_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
    eligible_status: JobStatus,
) -> None:
    mgr_headers = _login_headers(issue_client, "manager.user")
    part_lnb = seeded_env["part_lnb"]
    approved = _request_and_approve(
        issue_client,
        seeded_env,
        items_payload=[{"part_id": str(part_lnb.part_id), "requested_quantity": "2.000"}],  # type: ignore[attr-defined]
    )
    req_id = approved["part_request_id"]
    req_item_id = approved["items"][0]["request_item_id"]  # type: ignore[index]

    with sqlite_session_factory() as session:
        session.execute(
            update(service_job)
            .where(service_job.c.job_id == seeded_env["job_id"])
            .values(current_status=eligible_status.value)
        )
        session.commit()

    summary_resp = issue_client.get(
        f"/api/v1/part-issues/requests/{req_id}/summary",
        headers=mgr_headers,
    )
    assert summary_resp.status_code == 200
    assert summary_resp.json()["is_eligible_for_issue"] is True

    issue_resp = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req_id,
            "items": [{"request_item_id": req_item_id, "issued_quantity": "2.000"}],
        },
    )
    assert issue_resp.status_code == 201
    assert issue_resp.json()["items"][0]["shop_balance_after"] == "18.000"


@pytest.mark.parametrize(
    "ineligible_status",
    [
        JobStatus.CREATED,
        JobStatus.AWAITING_CUSTOMER_APPROVAL,
        JobStatus.APPROVED,
        JobStatus.COMPLETED,
        JobStatus.CANCELLED,
        JobStatus.CLOSED,
    ],
)
def test_api_post_part_issues_rejected_for_ineligible_job_statuses(
    issue_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
    ineligible_status: JobStatus,
) -> None:
    mgr_headers = _login_headers(issue_client, "manager.user")
    part_lnb = seeded_env["part_lnb"]
    approved = _request_and_approve(
        issue_client,
        seeded_env,
        items_payload=[{"part_id": str(part_lnb.part_id), "requested_quantity": "3.000"}],  # type: ignore[attr-defined]
    )
    req_id = approved["part_request_id"]
    req_item_id = approved["items"][0]["request_item_id"]  # type: ignore[index]

    with sqlite_session_factory() as session:
        session.execute(
            update(service_job)
            .where(service_job.c.job_id == seeded_env["job_id"])
            .values(current_status=ineligible_status.value)
        )
        session.commit()

    summary_resp = issue_client.get(
        f"/api/v1/part-issues/requests/{req_id}/summary",
        headers=mgr_headers,
    )
    assert summary_resp.status_code == 200
    assert summary_resp.json()["is_eligible_for_issue"] is False

    issue_resp = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req_id,
            "items": [{"request_item_id": req_item_id, "issued_quantity": "3.000"}],
        },
    )
    assert issue_resp.status_code == 422
    body = issue_resp.json()
    assert body["code"] == "JOB_NOT_ELIGIBLE_FOR_PART_ISSUE"
    assert ineligible_status.value in body["detail"]

    # Verify rollback: SHOP balance unchanged, no part_issue, no ISSUE movement, no audit log
    with sqlite_session_factory() as session:
        qty = session.execute(
            select(stock_balance.c.quantity_on_hand).where(
                stock_balance.c.part_id == part_lnb.part_id,  # type: ignore[attr-defined]
            )
        ).scalar_one()
        issue_count = session.execute(select(func.count()).select_from(part_issue)).scalar_one()
        mv_count = session.execute(
            select(func.count())
            .select_from(stock_movement)
            .where(stock_movement.c.movement_type == "ISSUE")
        ).scalar_one()
        audit_count = session.execute(
            select(func.count()).select_from(AuditLog).where(AuditLog.action_type == "PART_ISSUED")
        ).scalar_one()

    assert Decimal(qty) == Decimal("20.000")
    assert issue_count == 0
    assert mv_count == 0
    assert audit_count == 0


def test_api_completed_job_rejects_late_issue_and_preserves_reconciliation_gate(
    issue_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> None:
    """Completing a job after reconciling parts blocks late issuing and preserves closure gate."""
    mgr_headers = _login_headers(issue_client, "manager.user")
    tech_headers = _login_headers(issue_client, "tech1.user")
    part_lnb = seeded_env["part_lnb"]
    job_id = seeded_env["job_id"]

    # Two approved requests created while job is IN_PROGRESS
    req1 = _request_and_approve(
        issue_client,
        seeded_env,
        items_payload=[{"part_id": str(part_lnb.part_id), "requested_quantity": "2.000"}],  # type: ignore[attr-defined]
    )
    req2 = _request_and_approve(
        issue_client,
        seeded_env,
        items_payload=[{"part_id": str(part_lnb.part_id), "requested_quantity": "1.000"}],  # type: ignore[attr-defined]
    )

    # Issue req1 while IN_PROGRESS -> job cannot be closed yet
    issue1 = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req1["part_request_id"],
            "items": [
                {
                    "request_item_id": req1["items"][0]["request_item_id"],  # type: ignore[index]
                    "issued_quantity": "2.000",
                }
            ],
        },
    )
    assert issue1.status_code == 201
    issue_item_id = issue1.json()["items"][0]["issue_item_id"]

    gate_before = issue_client.get(
        f"/api/v1/parts-reconciliation/jobs/{job_id}/closure-check",
        headers=mgr_headers,
    )
    assert gate_before.status_code == 200
    assert gate_before.json()["can_close_job"] is False
    assert gate_before.json()["total_outstanding_quantity"] == "2.000"

    # Technician consumes all issued parts -> reconciliation gate becomes ready
    consume = issue_client.post(
        "/api/v1/part-consumptions",
        headers=tech_headers,
        json={
            "issue_item_id": issue_item_id,
            "consumed_quantity": "2.000",
            "job_id": str(job_id),
        },
    )
    assert consume.status_code == 201

    gate_reconciled = issue_client.get(
        f"/api/v1/parts-reconciliation/jobs/{job_id}/closure-check",
        headers=mgr_headers,
    )
    assert gate_reconciled.status_code == 200
    assert gate_reconciled.json()["can_close_job"] is True

    # Transition job to COMPLETED
    with sqlite_session_factory() as session:
        session.execute(
            update(service_job)
            .where(service_job.c.job_id == job_id)
            .values(current_status=JobStatus.COMPLETED.value, completed_at=datetime.now(UTC))
        )
        session.commit()

    # Manager attempting to issue req2 to the COMPLETED job must be rejected
    late_issue = issue_client.post(
        "/api/v1/part-issues",
        headers=mgr_headers,
        json={
            "part_request_id": req2["part_request_id"],
            "items": [
                {
                    "request_item_id": req2["items"][0]["request_item_id"],  # type: ignore[index]
                    "issued_quantity": "1.000",
                }
            ],
        },
    )
    assert late_issue.status_code == 422
    assert late_issue.json()["code"] == "JOB_NOT_ELIGIBLE_FOR_PART_ISSUE"

    # Reconciliation gate remains clean with zero outstanding parts
    gate_after = issue_client.get(
        f"/api/v1/parts-reconciliation/jobs/{job_id}/closure-check",
        headers=mgr_headers,
    )
    assert gate_after.status_code == 200
    assert gate_after.json()["can_close_job"] is True
    assert gate_after.json()["total_outstanding_quantity"] == "0.000"
