"""End-to-end API, RBAC, IDOR, closure-gate & concurrency tests for M6-08 reconciliation."""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, insert, select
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
    service_job,
    service_request,
    stock_movement,
    technician,
    technician_assignment,
)
from app.models.security import AuditLog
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


def _seed_factory(factory: sessionmaker[Session]) -> dict[str, object]:
    with factory() as session:
        role_repo = SqlAlchemyRoleRepository(session)
        for role_def in STANDARD_ROLE_DEFINITIONS:
            role_repo.ensure_role(role_def.role_name, role_def.description)

        user_repo = SqlAlchemyStaffUserRepository(session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)

        manager = user_repo.create(
            full_name="Amal Manager",
            email="mgr.rec.api@silverline.example.com",
            username="mgr.rec.api",
            password_hash=pw_hash,
            phone="+94770001101",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech1 = user_repo.create(
            full_name="Kasun Tech",
            email="tech1.rec.api@silverline.example.com",
            username="tech1.rec.api",
            password_hash=pw_hash,
            phone="+94770001102",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        tech2 = user_repo.create(
            full_name="Ruwan Tech",
            email="tech2.rec.api@silverline.example.com",
            username="tech2.rec.api",
            password_hash=pw_hash,
            phone="+94770001103",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        front_desk = user_repo.create(
            full_name="Nimali Desk",
            email="desk.rec.api@silverline.example.com",
            username="desk.rec.api",
            password_hash=pw_hash,
            phone="+94770001104",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )

        tech1_id = uuid.uuid4()
        tech2_id = uuid.uuid4()
        session.execute(
            insert(technician).values(
                [
                    {
                        "technician_id": tech1_id,
                        "user_id": tech1.user_id,
                        "employee_code": "TECH-RA1",
                        "employment_status": "ACTIVE",
                    },
                    {
                        "technician_id": tech2_id,
                        "user_id": tech2.user_id,
                        "employee_code": "TECH-RA2",
                        "employment_status": "ACTIVE",
                    },
                ]
            )
        )

        cust_id = uuid.uuid4()
        session.execute(
            insert(customer).values(
                customer_id=cust_id,
                customer_code="CUST-RA01",
                full_name="Nuwan Jayasinghe",
                phone_primary="+94772223344",
            )
        )
        sr_id = uuid.uuid4()
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number="SR-2026-RA01",
                customer_id=cust_id,
                created_by_user_id=front_desk.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="LNB and cable job",
                request_status="CONVERTED",
            )
        )
        job1_id = uuid.uuid4()
        job2_id = uuid.uuid4()
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                [
                    {
                        "job_id": job1_id,
                        "job_number": "JOB-2026-RA01",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "DTV_REPAIR",
                        "service_mode": "ON_SITE",
                        "priority": "HIGH",
                        "current_status": "IN_PROGRESS",
                        "received_at": now,
                    },
                    {
                        "job_id": job2_id,
                        "job_number": "JOB-2026-RA02",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "MOBILE_REPAIR",
                        "service_mode": "IN_STORE",
                        "priority": "NORMAL",
                        "current_status": "ASSIGNED",
                        "received_at": now,
                    },
                ]
            )
        )
        session.execute(
            insert(technician_assignment).values(
                [
                    {
                        "assignment_id": uuid.uuid4(),
                        "job_id": job1_id,
                        "technician_id": tech1_id,
                        "assigned_by_user_id": manager.user_id,
                        "assignment_role": "PRIMARY",
                        "assignment_status": "ACTIVE",
                        "assigned_at": now,
                    },
                    {
                        "assignment_id": uuid.uuid4(),
                        "job_id": job2_id,
                        "technician_id": tech2_id,
                        "assigned_by_user_id": manager.user_id,
                        "assignment_role": "PRIMARY",
                        "assignment_status": "ACTIVE",
                        "assigned_at": now,
                    },
                ]
            )
        )
        session.commit()

        part_repo = SqlAlchemyPartRepository(session)
        part_lnb = part_repo.create(
            sku="LNB-RA1",
            part_name="Ku-Band LNB",
            unit_of_measure="PCS",
            reorder_level=Decimal("3.000"),
        )
        loc_repo = SqlAlchemyStockLocationRepository(session)
        bal_repo = SqlAlchemyStockBalanceRepository(session)
        shop = loc_repo.create(location_name="Common Shop Store")
        bal_repo.record_opening_stock(
            part_id=part_lnb.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("20.000"),
            performed_by_user_id=manager.user_id,
            reference_note="Opening LNB stock",
        )

    return {
        "manager": manager,
        "tech1": tech1,
        "tech2": tech2,
        "front_desk": front_desk,
        "tech1_id": tech1_id,
        "tech2_id": tech2_id,
        "job1_id": job1_id,
        "job2_id": job2_id,
        "part_lnb": part_lnb,
        "shop": shop,
    }


def _make_app(factory: sessionmaker[Session]):
    settings = Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (M6-08 Reconciliation Tests)",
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
def recon_client(
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> Iterator[TestClient]:
    app = _make_app(sqlite_session_factory)
    with TestClient(app) as client:
        yield client


@contextmanager
def _file_sqlite_env(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, sessionmaker[Session], dict[str, object]]]:
    db_file = tmp_path / "m6_08_concurrency.db"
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
    env = _seed_factory(factory)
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


def _issue_batch_via_api(
    client: TestClient,
    env: dict[str, object],
    *,
    tech_username: str = "tech1.rec.api",
    job_key: str = "job1_id",
    qty: str = "5.000",
) -> dict[str, object]:
    tech_h = _login_headers(client, tech_username)
    mgr_h = _login_headers(client, "mgr.rec.api")
    req = client.post(
        "/api/v1/part-requests",
        headers=tech_h,
        json={
            "job_id": str(env[job_key]),
            "items": [
                {
                    "part_id": str(env["part_lnb"].part_id),  # type: ignore[attr-defined]
                    "requested_quantity": qty,
                }
            ],
        },
    )
    assert req.status_code == 201
    req_body = req.json()
    rev = client.post(
        f"/api/v1/part-requests/{req_body['part_request_id']}/review",
        headers=mgr_h,
        json={
            "items": [
                {
                    "request_item_id": req_body["items"][0]["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": qty,
                }
            ]
        },
    )
    assert rev.status_code == 200
    iss = client.post(
        "/api/v1/part-issues",
        headers=mgr_h,
        json={
            "part_request_id": req_body["part_request_id"],
            "items": [
                {
                    "request_item_id": req_body["items"][0]["request_item_id"],
                    "issued_quantity": qty,
                }
            ],
        },
    )
    assert iss.status_code == 201
    return iss.json()


def test_end_to_end_m602_through_m608_reconciliation_lifecycle(
    recon_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    issued = _issue_batch_via_api(recon_client, seeded_env, qty="5.000")
    part_issue_id = issued["part_issue_id"]
    issue_item_id = issued["items"][0]["issue_item_id"]
    tech_h = _login_headers(recon_client, "tech1.rec.api")
    mgr_h = _login_headers(recon_client, "mgr.rec.api")
    part_id = seeded_env["part_lnb"].part_id  # type: ignore[attr-defined]
    shop_id = seeded_env["shop"].stock_location_id  # type: ignore[attr-defined]

    # Consume 2.000, return 1.000 GOOD -> 2.000 outstanding; SHOP = 20 - 5 + 1 = 16.000
    assert (
        recon_client.post(
            "/api/v1/part-consumptions",
            headers=tech_h,
            json={"issue_item_id": issue_item_id, "consumed_quantity": "2.000"},
        ).status_code
        == 201
    )
    assert (
        recon_client.post(
            "/api/v1/part-returns",
            headers=tech_h,
            json={
                "part_issue_id": part_issue_id,
                "items": [
                    {
                        "issue_item_id": issue_item_id,
                        "returned_quantity": "1.000",
                        "item_condition": "GOOD",
                    }
                ],
            },
        ).status_code
        == 201
    )

    # List unresolved items, custody report, unresolved issues, and closure-check
    items_resp = recon_client.get(
        f"/api/v1/parts-reconciliation/items?unresolved_only=true&job_id={seeded_env['job1_id']}",
        headers=mgr_h,
    )
    assert items_resp.status_code == 200
    assert items_resp.json()["total"] == 1
    assert items_resp.json()["items"][0]["outstanding_quantity"] == "2.000"

    custody_resp = recon_client.get(
        "/api/v1/parts-reconciliation/technicians/custody", headers=tech_h
    )
    assert custody_resp.status_code == 200
    assert len(custody_resp.json()) == 1
    assert custody_resp.json()[0]["total_outstanding_quantity"] == "2.000"

    unres_resp = recon_client.get("/api/v1/parts-reconciliation/issues/unresolved", headers=mgr_h)
    assert unres_resp.status_code == 200
    assert unres_resp.json()["total"] == 1

    closure_before = recon_client.get(
        f"/api/v1/parts-reconciliation/jobs/{seeded_env['job1_id']}/closure-check",
        headers=mgr_h,
    )
    assert closure_before.status_code == 200
    assert closure_before.json()["can_close_job"] is False
    assert closure_before.json()["total_outstanding_quantity"] == "2.000"

    # Manager reconciles remaining 2.000 via discrepancy adjustment
    adj = recon_client.post(
        "/api/v1/parts-reconciliation/discrepancies",
        headers=mgr_h,
        json={
            "issue_item_id": issue_item_id,
            "adjustment_quantity": "2.000",
            "discrepancy_type": "LOST",
            "reason": "Missing from technician field kit after verification",
            "reference_code": "REC-API-01",
        },
    )
    assert adj.status_code == 201
    assert adj.json()["outstanding_quantity"] == "0.000"
    assert adj.json()["is_reconciled"] is True

    # SHOP stock balance unchanged at 16.000
    bal = recon_client.get(
        f"/api/v1/stock-balances/parts/{part_id}/locations/{shop_id}",
        headers=mgr_h,
    )
    assert bal.status_code == 200
    assert bal.json()["quantity_on_hand"] == "16.000"

    # Traceable detail shows 1 consumption, 1 return, 1 adjustment
    det = recon_client.get(f"/api/v1/parts-reconciliation/items/{issue_item_id}", headers=tech_h)
    assert det.status_code == 200
    det_body = det.json()
    assert det_body["is_reconciled"] is True
    assert len(det_body["consumptions"]) == 1
    assert len(det_body["returns"]) == 1
    assert len(det_body["adjustments"]) == 1
    assert det_body["adjustments"][0]["discrepancy_type"] == "LOST"

    # Closure check now passes!
    closure_after = recon_client.get(
        f"/api/v1/parts-reconciliation/jobs/{seeded_env['job1_id']}/closure-check",
        headers=mgr_h,
    )
    assert closure_after.status_code == 200
    assert closure_after.json()["can_close_job"] is True
    assert closure_after.json()["unresolved_item_count"] == 0


def test_rbac_idor_and_validation_matrix(
    recon_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    issued = _issue_batch_via_api(recon_client, seeded_env, qty="4.000")
    issue_item_id = issued["items"][0]["issue_item_id"]
    tech1_h = _login_headers(recon_client, "tech1.rec.api")
    tech2_h = _login_headers(recon_client, "tech2.rec.api")
    mgr_h = _login_headers(recon_client, "mgr.rec.api")
    desk_h = _login_headers(recon_client, "desk.rec.api")

    adj_payload = {
        "issue_item_id": issue_item_id,
        "adjustment_quantity": "1.000",
        "discrepancy_type": "LOST",
        "reason": "Verified missing unit",
    }

    # Unauthenticated -> 401
    for path in (
        "/api/v1/parts-reconciliation/items",
        f"/api/v1/parts-reconciliation/items/{issue_item_id}",
        "/api/v1/parts-reconciliation/technicians/custody",
        "/api/v1/parts-reconciliation/issues/unresolved",
        f"/api/v1/parts-reconciliation/jobs/{seeded_env['job1_id']}/closure-check",
    ):
        assert recon_client.get(path).status_code == 401
    assert (
        recon_client.post(
            "/api/v1/parts-reconciliation/discrepancies", json=adj_payload
        ).status_code
        == 401
    )

    # Front Desk -> 403 on all reconciliation endpoints
    assert recon_client.get("/api/v1/parts-reconciliation/items", headers=desk_h).status_code == 403
    assert (
        recon_client.post(
            "/api/v1/parts-reconciliation/discrepancies", headers=desk_h, json=adj_payload
        ).status_code
        == 403
    )

    # Technician -> 403 on POST /discrepancies
    assert (
        recon_client.post(
            "/api/v1/parts-reconciliation/discrepancies", headers=tech1_h, json=adj_payload
        ).status_code
        == 403
    )

    # Cross-technician IDOR: tech2 gets 404 on tech1's item & job, 403 on technician_id filter
    assert (
        recon_client.get(
            f"/api/v1/parts-reconciliation/items/{issue_item_id}", headers=tech2_h
        ).status_code
        == 404
    )
    assert (
        recon_client.get(
            f"/api/v1/parts-reconciliation/jobs/{seeded_env['job1_id']}/closure-check",
            headers=tech2_h,
        ).status_code
        == 404
    )
    for url in (
        f"/api/v1/parts-reconciliation/items?technician_id={seeded_env['tech1_id']}",
        f"/api/v1/parts-reconciliation/technicians/custody?technician_id={seeded_env['tech1_id']}",
        f"/api/v1/parts-reconciliation/issues/unresolved?technician_id={seeded_env['tech1_id']}",
    ):
        resp = recon_client.get(url, headers=tech2_h)
        assert resp.status_code == 403
        assert resp.json()["code"] == "CROSS_TECHNICIAN_ACCESS_FORBIDDEN"

    # Missing IDs -> 404
    missing_id = uuid.uuid4()
    assert (
        recon_client.get(
            f"/api/v1/parts-reconciliation/items/{missing_id}", headers=mgr_h
        ).status_code
        == 404
    )
    assert (
        recon_client.get(
            f"/api/v1/parts-reconciliation/jobs/{missing_id}/closure-check", headers=mgr_h
        ).status_code
        == 404
    )
    assert (
        recon_client.post(
            "/api/v1/parts-reconciliation/discrepancies",
            headers=mgr_h,
            json={**adj_payload, "issue_item_id": str(missing_id)},
        ).status_code
        == 404
    )

    # Validation errors -> 422
    for bad in (
        {**adj_payload, "adjustment_quantity": "0"},
        {**adj_payload, "adjustment_quantity": "-1"},
        {**adj_payload, "adjustment_quantity": "1.1234"},
        {**adj_payload, "adjustment_quantity": True},
        {**adj_payload, "discrepancy_type": "STOLEN"},
        {**adj_payload, "reason": "bad"},
        {**adj_payload, "reason": "[RECON:LOST] forged"},
        {**adj_payload, "reference_code": "BAD[REF]"},
        {**adj_payload, "performed_by_user_id": str(seeded_env["tech1"].user_id)},  # type: ignore[attr-defined]
    ):
        assert (
            recon_client.post(
                "/api/v1/parts-reconciliation/discrepancies", headers=mgr_h, json=bad
            ).status_code
            == 422
        )


def test_concurrent_discrepancy_adjustment_and_duplicate_ref(tmp_path: Path) -> None:
    """Concurrent over-adjustment -> [201, 422]; concurrent duplicate ref -> [201, 409]."""
    with _file_sqlite_env(tmp_path) as (client, factory, env):
        issued = _issue_batch_via_api(client, env, qty="5.000")
        issue_item_id = issued["items"][0]["issue_item_id"]
        mgr_h = _login_headers(client, "mgr.rec.api")

        p_over = {
            "issue_item_id": issue_item_id,
            "adjustment_quantity": "4.000",
            "discrepancy_type": "LOST",
            "reason": "Concurrent loss adjustment test",
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(
                client.post,
                "/api/v1/parts-reconciliation/discrepancies",
                headers=mgr_h,
                json=p_over,
            )
            f2 = pool.submit(
                client.post,
                "/api/v1/parts-reconciliation/discrepancies",
                headers=mgr_h,
                json=p_over,
            )
            r1, r2 = f1.result(), f2.result()
        assert sorted([r1.status_code, r2.status_code]) == [201, 422]
        loser = r1 if r1.status_code == 422 else r2
        assert loser.json()["code"] == "ADJUSTMENT_QUANTITY_EXCEEDS_OUTSTANDING"

        p_dup = {
            "issue_item_id": issue_item_id,
            "adjustment_quantity": "1.000",
            "discrepancy_type": "DAMAGED_WRITE_OFF",
            "reason": "Concurrent duplicate reference code test",
            "reference_code": "RECON-RACE-01",
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(
                client.post, "/api/v1/parts-reconciliation/discrepancies", headers=mgr_h, json=p_dup
            )
            fb = pool.submit(
                client.post, "/api/v1/parts-reconciliation/discrepancies", headers=mgr_h, json=p_dup
            )
            ra, rb = fa.result(), fb.result()
        assert sorted([ra.status_code, rb.status_code]) == [201, 409]
        loser2 = ra if ra.status_code == 409 else rb
        assert loser2.json()["code"] == "DUPLICATE_RECONCILIATION_ADJUSTMENT"

        with factory() as session:
            mv_count = session.execute(
                select(func.count())
                .select_from(stock_movement)
                .where(
                    stock_movement.c.issue_item_id == uuid.UUID(issue_item_id),
                    stock_movement.c.consumption_id.is_(None),
                    stock_movement.c.return_item_id.is_(None),
                    stock_movement.c.movement_type.in_(["ADJUSTMENT", "DAMAGE"]),
                )
            ).scalar_one()
            audits = session.execute(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action_type == "PART_RECONCILIATION_ADJUSTED")
            ).scalar_one()
        assert mv_count == 2
        assert audits == 2


def test_openapi_exposes_parts_reconciliation_endpoints(recon_client: TestClient) -> None:
    spec = recon_client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/api/v1/parts-reconciliation/items" in paths
    assert "/api/v1/parts-reconciliation/items/{issue_item_id}" in paths
    assert "/api/v1/parts-reconciliation/technicians/custody" in paths
    assert "/api/v1/parts-reconciliation/issues/unresolved" in paths
    assert "/api/v1/parts-reconciliation/discrepancies" in paths
    assert "/api/v1/parts-reconciliation/jobs/{job_id}/closure-check" in paths
