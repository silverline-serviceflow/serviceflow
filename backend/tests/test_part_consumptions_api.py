"""End-to-end API, RBAC, IDOR, and concurrency tests for M6-06 parts consumption."""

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
    part_consumption,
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
            email="manager@silverline.example.com",
            username="manager.user",
            password_hash=pw_hash,
            phone="+94770000601",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech1 = user_repo.create(
            full_name="Kasun Tech",
            email="tech1@silverline.example.com",
            username="tech1.user",
            password_hash=pw_hash,
            phone="+94770000602",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        tech2 = user_repo.create(
            full_name="Ruwan Tech",
            email="tech2@silverline.example.com",
            username="tech2.user",
            password_hash=pw_hash,
            phone="+94770000603",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        front_desk = user_repo.create(
            full_name="Nimali Desk",
            email="desk@silverline.example.com",
            username="desk.user",
            password_hash=pw_hash,
            phone="+94770000604",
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
                        "employee_code": "TECH-701",
                        "employment_status": "ACTIVE",
                    },
                    {
                        "technician_id": tech2_id,
                        "user_id": tech2.user_id,
                        "employee_code": "TECH-702",
                        "employment_status": "ACTIVE",
                    },
                ]
            )
        )

        cust_id = uuid.uuid4()
        session.execute(
            insert(customer).values(
                customer_id=cust_id,
                customer_code="CUST-7001",
                full_name="Nalin Wijesinghe",
                phone_primary="+94778889900",
            )
        )
        sr_id = uuid.uuid4()
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number="SR-2026-7001",
                customer_id=cust_id,
                created_by_user_id=front_desk.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="Dish repair",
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
                        "job_number": "JOB-2026-7001",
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
                        "job_number": "JOB-2026-7002",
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
            sku="LNB-701",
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
        app_name="Silverline ServiceFlow API (M6-06 Consumption Tests)",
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
def consumption_client(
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
    db_file = tmp_path / "m6_06_concurrency.db"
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


def _issue_line_via_api(
    client: TestClient,
    env: dict[str, object],
    *,
    tech_username: str = "tech1.user",
    job_key: str = "job1_id",
    qty: str = "5.000",
) -> dict[str, object]:
    tech_h = _login_headers(client, tech_username)
    mgr_h = _login_headers(client, "manager.user")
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
    return iss.json()["items"][0]


def test_full_m602_to_m606_lifecycle_without_double_stock_deduction(
    consumption_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    issued_item = _issue_line_via_api(consumption_client, seeded_env, qty="5.000")
    issue_item_id = issued_item["issue_item_id"]
    tech_h = _login_headers(consumption_client, "tech1.user")
    mgr_h = _login_headers(consumption_client, "manager.user")
    part_id = seeded_env["part_lnb"].part_id  # type: ignore[attr-defined]
    shop_id = seeded_env["shop"].stock_location_id  # type: ignore[attr-defined]

    # Outstanding before consumption is 5.000
    out_before = consumption_client.get(
        f"/api/v1/part-consumptions/issue-items/{issue_item_id}/outstanding",
        headers=tech_h,
    )
    assert out_before.status_code == 200
    assert out_before.json()["outstanding_quantity"] == "5.000"

    # Consume 2.250 then 2.750
    c1 = consumption_client.post(
        "/api/v1/part-consumptions",
        headers=tech_h,
        json={
            "issue_item_id": issue_item_id,
            "consumed_quantity": "2.250",
            "job_id": str(seeded_env["job1_id"]),
            "notes": "First install batch",
            "reference_code": "CONS-API-01",
        },
    )
    assert c1.status_code == 201
    assert c1.json()["outstanding_quantity"] == "2.750"
    assert c1.json()["movement_id"] is not None

    c2 = consumption_client.post(
        "/api/v1/part-consumptions",
        headers=tech_h,
        json={
            "issue_item_id": issue_item_id,
            "consumed_quantity": "2.750",
        },
    )
    assert c2.status_code == 201
    assert c2.json()["outstanding_quantity"] == "0.000"

    # SHOP stock balance must STILL be 15.000 (20 opening - 5 issued, NOT deducted again!)
    bal = consumption_client.get(
        f"/api/v1/stock-balances/parts/{part_id}/locations/{shop_id}",
        headers=mgr_h,
    )
    assert bal.status_code == 200
    assert bal.json()["quantity_on_hand"] == "15.000"

    # Both Technician (own) and Manager (all) can list & inspect consumption records
    for headers in (tech_h, mgr_h):
        lst = consumption_client.get(
            f"/api/v1/part-consumptions?issue_item_id={issue_item_id}",
            headers=headers,
        )
        assert lst.status_code == 200
        assert lst.json()["total"] == 2

        det = consumption_client.get(
            f"/api/v1/part-consumptions/{c1.json()['consumption_id']}",
            headers=headers,
        )
        assert det.status_code == 200
        assert det.json()["consumed_quantity"] == "2.250"


def test_rbac_idor_and_validation_matrix(
    consumption_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    issued_item = _issue_line_via_api(consumption_client, seeded_env, qty="5.000")
    issue_item_id = issued_item["issue_item_id"]
    tech1_h = _login_headers(consumption_client, "tech1.user")
    tech2_h = _login_headers(consumption_client, "tech2.user")
    mgr_h = _login_headers(consumption_client, "manager.user")
    desk_h = _login_headers(consumption_client, "desk.user")

    sample = {"issue_item_id": issue_item_id, "consumed_quantity": "1.000"}

    # Unauthenticated -> 401
    assert consumption_client.post("/api/v1/part-consumptions", json=sample).status_code == 401
    assert consumption_client.get("/api/v1/part-consumptions").status_code == 401
    assert consumption_client.get(f"/api/v1/part-consumptions/{uuid.uuid4()}").status_code == 401
    assert (
        consumption_client.get(
            f"/api/v1/part-consumptions/issue-items/{issue_item_id}/outstanding"
        ).status_code
        == 401
    )

    # Manager-only cannot record (403) but CAN view (200)
    assert (
        consumption_client.post("/api/v1/part-consumptions", headers=mgr_h, json=sample).status_code
        == 403
    )
    assert consumption_client.get("/api/v1/part-consumptions", headers=mgr_h).status_code == 200

    # Front Desk rejected on both record & view (403)
    assert (
        consumption_client.post(
            "/api/v1/part-consumptions", headers=desk_h, json=sample
        ).status_code
        == 403
    )
    assert consumption_client.get("/api/v1/part-consumptions", headers=desk_h).status_code == 403

    # Tech1 records one consumption
    c1 = consumption_client.post("/api/v1/part-consumptions", headers=tech1_h, json=sample)
    assert c1.status_code == 201
    c1_id = c1.json()["consumption_id"]

    # Tech2 cannot record on Tech1's issue item (403), cannot view Tech1's detail/outstanding (404)
    cross_post = consumption_client.post("/api/v1/part-consumptions", headers=tech2_h, json=sample)
    assert cross_post.status_code == 403
    assert cross_post.json()["code"] == "ISSUE_ITEM_NOT_OWNED_BY_TECHNICIAN"

    assert (
        consumption_client.get(f"/api/v1/part-consumptions/{c1_id}", headers=tech2_h).status_code
        == 404
    )
    assert (
        consumption_client.get(
            f"/api/v1/part-consumptions/issue-items/{issue_item_id}/outstanding",
            headers=tech2_h,
        ).status_code
        == 404
    )

    # Invalid quantities & forged extra fields -> 422
    for bad_qty in ("0", "-1.000", "1.1234", "NaN", True):
        r_bad = consumption_client.post(
            "/api/v1/part-consumptions",
            headers=tech1_h,
            json={"issue_item_id": issue_item_id, "consumed_quantity": bad_qty},
        )
        assert r_bad.status_code == 422

    r_forged = consumption_client.post(
        "/api/v1/part-consumptions",
        headers=tech1_h,
        json={**sample, "consumed_by_technician_id": str(seeded_env["tech2_id"])},
    )
    assert r_forged.status_code == 422


def test_concurrent_consumption_prevents_over_consumption(tmp_path: Path) -> None:
    """Two concurrent 4.000 consumptions against 5.000 issued: strictly one 201 and one 422."""
    with _file_sqlite_env(tmp_path) as (client, factory, env):
        issued_item = _issue_line_via_api(client, env, qty="5.000")
        issue_item_id = issued_item["issue_item_id"]
        tech_h = _login_headers(client, "tech1.user")
        payload = {"issue_item_id": issue_item_id, "consumed_quantity": "4.000"}

        def _consume():
            return client.post("/api/v1/part-consumptions", headers=tech_h, json=payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_consume)
            f2 = pool.submit(_consume)
            r1, r2 = f1.result(), f2.result()

        assert sorted([r1.status_code, r2.status_code]) == [201, 422]
        loser = r1 if r1.status_code == 422 else r2
        assert loser.json()["code"] == "CONSUMED_QUANTITY_EXCEEDS_OUTSTANDING"

        with factory() as session:
            count = session.execute(select(func.count()).select_from(part_consumption)).scalar_one()
            mv_count = session.execute(
                select(func.count())
                .select_from(stock_movement)
                .where(stock_movement.c.movement_type == "CONSUMPTION")
            ).scalar_one()
            audits = session.execute(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action_type == "PART_CONSUMED")
            ).scalar_one()
        assert count == 1
        assert mv_count == 1
        assert audits == 1


def test_openapi_exposes_part_consumption_endpoints(consumption_client: TestClient) -> None:
    spec = consumption_client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/api/v1/part-consumptions" in paths
    assert "post" in paths["/api/v1/part-consumptions"]
    assert "get" in paths["/api/v1/part-consumptions"]
    assert "/api/v1/part-consumptions/{consumption_id}" in paths
    assert "get" in paths["/api/v1/part-consumptions/{consumption_id}"]
    assert "/api/v1/part-consumptions/issue-items/{issue_item_id}/outstanding" in paths
    assert "get" in paths["/api/v1/part-consumptions/issue-items/{issue_item_id}/outstanding"]
