"""End-to-end API, RBAC, filter, immutability & reconciliation tests for M6-09 reports."""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, insert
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
    technician,
    technician_assignment,
)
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
            email="mgr.rpt.api@silverline.example.com",
            username="mgr.rpt.api",
            password_hash=pw_hash,
            phone="+94770001301",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech1 = user_repo.create(
            full_name="Kasun Tech",
            email="tech1.rpt.api@silverline.example.com",
            username="tech1.rpt.api",
            password_hash=pw_hash,
            phone="+94770001302",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        desk = user_repo.create(
            full_name="Nimali Desk",
            email="desk.rpt.api@silverline.example.com",
            username="desk.rpt.api",
            password_hash=pw_hash,
            phone="+94770001303",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )

        tech1_id = uuid.uuid4()
        session.execute(
            insert(technician).values(
                technician_id=tech1_id,
                user_id=tech1.user_id,
                employee_code="TECH-R91",
                employment_status="ACTIVE",
            )
        )
        cust_id = uuid.uuid4()
        session.execute(
            insert(customer).values(
                customer_id=cust_id,
                customer_code="CUST-R901",
                full_name="Pradeep Silva",
                phone_primary="+94778887766",
            )
        )
        sr_id = uuid.uuid4()
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number="SR-2026-R901",
                customer_id=cust_id,
                created_by_user_id=desk.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="M6-09 API report test",
                request_status="CONVERTED",
            )
        )
        job1_id = uuid.uuid4()
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                job_id=job1_id,
                job_number="JOB-2026-R901",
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
                job_id=job1_id,
                technician_id=tech1_id,
                assigned_by_user_id=manager.user_id,
                assignment_role="PRIMARY",
                assignment_status="ACTIVE",
                assigned_at=now,
            )
        )
        session.commit()

        part_repo = SqlAlchemyPartRepository(session)
        part_main = part_repo.create(
            sku="LNB-R91",
            part_name="Ku-Band LNB",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )
        part_low = part_repo.create(
            sku="CBL-R92",
            part_name="Low Stock Cable",
            unit_of_measure="MTR",
            reorder_level=Decimal("10.000"),
        )
        loc_repo = SqlAlchemyStockLocationRepository(session)
        bal_repo = SqlAlchemyStockBalanceRepository(session)
        shop = loc_repo.create(location_name="Common Shop Store")
        bal_repo.record_opening_stock(
            part_id=part_main.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("20.000"),
            performed_by_user_id=manager.user_id,
            reference_note="Opening LNB stock",
        )
        bal_repo.record_opening_stock(
            part_id=part_low.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("4.000"),
            performed_by_user_id=manager.user_id,
            reference_note="Opening low cable stock",
        )

    return {
        "manager": manager,
        "tech1": tech1,
        "desk": desk,
        "tech1_id": tech1_id,
        "job1_id": job1_id,
        "part_main": part_main,
        "part_low": part_low,
        "shop": shop,
    }


def _make_app(factory: sessionmaker[Session]):
    settings = Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (M6-09 Report Tests)",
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
def report_client() -> Iterator[tuple[TestClient, dict[str, object]]]:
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
    env = _seed_factory(factory)
    app = _make_app(factory)
    try:
        with TestClient(app) as client:
            yield client, env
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


def test_end_to_end_m609_ledger_filters_and_inventory_reports(
    report_client: tuple[TestClient, dict[str, object]],
) -> None:
    client, env = report_client
    mgr_h = _login_headers(client, "mgr.rpt.api")
    tech_h = _login_headers(client, "tech1.rpt.api")
    part_id = str(env["part_main"].part_id)  # type: ignore[attr-defined]
    shop_id = str(env["shop"].stock_location_id)  # type: ignore[attr-defined]

    # Run full request -> approve -> issue(5) -> consume(2) -> return(1 GOOD) -> 2 outstanding
    req = client.post(
        "/api/v1/part-requests",
        headers=tech_h,
        json={
            "job_id": str(env["job1_id"]),
            "items": [{"part_id": part_id, "requested_quantity": "5.000"}],
        },
    ).json()
    client.post(
        f"/api/v1/part-requests/{req['part_request_id']}/review",
        headers=mgr_h,
        json={
            "items": [
                {
                    "request_item_id": req["items"][0]["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": "5.000",
                }
            ]
        },
    )
    iss = client.post(
        "/api/v1/part-issues",
        headers=mgr_h,
        json={
            "part_request_id": req["part_request_id"],
            "items": [
                {
                    "request_item_id": req["items"][0]["request_item_id"],
                    "issued_quantity": "5.000",
                }
            ],
        },
    ).json()
    issue_item_id = iss["items"][0]["issue_item_id"]
    client.post(
        "/api/v1/part-consumptions",
        headers=tech_h,
        json={"issue_item_id": issue_item_id, "consumed_quantity": "2.000"},
    )
    client.post(
        "/api/v1/part-returns",
        headers=tech_h,
        json={
            "part_issue_id": iss["part_issue_id"],
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.000",
                    "item_condition": "GOOD",
                }
            ],
        },
    )

    today = datetime.now(UTC).date().isoformat()
    # 1. Stock movements list + filters (part, location, technician, job, type, date range)
    all_mv = client.get(
        f"/api/v1/stock-movements?part_id={part_id}&stock_location_id={shop_id}"
        f"&date_from={today}&date_to={today}",
        headers=mgr_h,
    )
    assert all_mv.status_code == 200
    assert all_mv.json()["total"] == 4  # RECEIPT, ISSUE, CONSUMPTION, RETURN

    by_tech_job = client.get(
        f"/api/v1/stock-movements?technician_id={env['tech1_id']}&job_id={env['job1_id']}"
        "&movement_type=RETURN",
        headers=mgr_h,
    )
    assert by_tech_job.status_code == 200
    assert by_tech_job.json()["total"] == 1
    mv_id = by_tech_job.json()["items"][0]["movement_id"]

    # Detail endpoint
    det = client.get(f"/api/v1/stock-movements/{mv_id}", headers=mgr_h)
    assert det.status_code == 200
    assert det.json()["movement_type"] == "RETURN"
    assert det.json()["sku"] == "LNB-R91"
    assert det.json()["job_number"] == "JOB-2026-R901"

    # Invalid date range -> 400 INVALID_DATE_RANGE
    bad_dates = client.get(
        "/api/v1/stock-movements?date_from=2026-12-31&date_to=2026-01-01",
        headers=mgr_h,
    )
    assert bad_dates.status_code == 400
    assert bad_dates.json()["code"] == "INVALID_DATE_RANGE"

    # Date.max -> 400 INVALID_DATE_RANGE
    max_date = client.get(
        f"/api/v1/stock-movements?date_to={date.max.isoformat()}",
        headers=mgr_h,
    )
    assert max_date.status_code == 400

    # 2. Stock-by-location report reconciles with stock_balance (16.000) and shows custody (2.000)
    stock_rep = client.get("/api/v1/inventory-reports/stock-by-location", headers=mgr_h)
    assert stock_rep.status_code == 200
    by_sku = {row["sku"]: row for row in stock_rep.json()["items"]}
    assert by_sku["LNB-R91"]["quantity_on_hand"] == "16.000"
    assert by_sku["LNB-R91"]["ledger_net_quantity"] == "16.000"
    assert by_sku["LNB-R91"]["is_balanced"] is True
    assert by_sku["LNB-R91"]["outstanding_custody_quantity"] == "2.000"

    # 3. Technician custody report
    custody_rep = client.get("/api/v1/inventory-reports/technician-custody", headers=mgr_h)
    assert custody_rep.status_code == 200
    assert custody_rep.json()["total_technicians"] == 1
    assert custody_rep.json()["total_outstanding_quantity"] == "2.000"

    # 4. Low-stock report
    low_rep = client.get("/api/v1/inventory-reports/low-stock", headers=mgr_h)
    assert low_rep.status_code == 200
    assert low_rep.json()["total"] == 1
    assert low_rep.json()["items"][0]["sku"] == "CBL-R92"
    assert low_rep.json()["items"][0]["shortfall_quantity"] == "6.000"


def test_rbac_immutability_and_openapi_contract(
    report_client: tuple[TestClient, dict[str, object]],
) -> None:
    client, _env = report_client
    mgr_h = _login_headers(client, "mgr.rpt.api")
    tech_h = _login_headers(client, "tech1.rpt.api")
    desk_h = _login_headers(client, "desk.rpt.api")
    missing_id = uuid.uuid4()

    endpoints = (
        "/api/v1/stock-movements",
        f"/api/v1/stock-movements/{missing_id}",
        "/api/v1/inventory-reports/stock-by-location",
        "/api/v1/inventory-reports/technician-custody",
        "/api/v1/inventory-reports/low-stock",
    )

    # Unauthenticated -> 401
    for path in endpoints:
        assert client.get(path).status_code == 401

    # Technician & Front Desk -> 403 on all M6-09 endpoints
    for headers in (tech_h, desk_h):
        for path in endpoints:
            assert client.get(path, headers=headers).status_code == 403

    # Missing movement ID -> 404 for Manager
    assert client.get(f"/api/v1/stock-movements/{missing_id}", headers=mgr_h).status_code == 404

    # Immutability: movement history cannot be modified through ordinary CRUD endpoints -> 405
    assert client.post("/api/v1/stock-movements", headers=mgr_h, json={}).status_code == 405
    assert (
        client.put(f"/api/v1/stock-movements/{missing_id}", headers=mgr_h, json={}).status_code
        == 405
    )
    assert (
        client.patch(f"/api/v1/stock-movements/{missing_id}", headers=mgr_h, json={}).status_code
        == 405
    )
    assert client.delete(f"/api/v1/stock-movements/{missing_id}", headers=mgr_h).status_code == 405

    # OpenAPI exposes strictly GET routes for M6-09
    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert list(paths["/api/v1/stock-movements"].keys()) == ["get"]
    assert list(paths["/api/v1/stock-movements/{movement_id}"].keys()) == ["get"]
    assert list(paths["/api/v1/inventory-reports/stock-by-location"].keys()) == ["get"]
    assert list(paths["/api/v1/inventory-reports/technician-custody"].keys()) == ["get"]
    assert list(paths["/api/v1/inventory-reports/low-stock"].keys()) == ["get"]
