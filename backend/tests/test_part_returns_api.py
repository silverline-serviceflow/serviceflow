"""End-to-end API, RBAC, IDOR, condition-policy, and concurrency tests for M6-07 returns."""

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
    part_return,
    part_return_item,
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
            email="mgr.ret.api@silverline.example.com",
            username="mgr.ret.api",
            password_hash=pw_hash,
            phone="+94770000901",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        manager2 = user_repo.create(
            full_name="Saman Manager",
            email="mgr2.ret.api@silverline.example.com",
            username="mgr2.ret.api",
            password_hash=pw_hash,
            phone="+94770000902",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech1 = user_repo.create(
            full_name="Kasun Tech",
            email="tech1.ret.api@silverline.example.com",
            username="tech1.ret.api",
            password_hash=pw_hash,
            phone="+94770000903",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        tech2 = user_repo.create(
            full_name="Ruwan Tech",
            email="tech2.ret.api@silverline.example.com",
            username="tech2.ret.api",
            password_hash=pw_hash,
            phone="+94770000904",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        front_desk = user_repo.create(
            full_name="Nimali Desk",
            email="desk.ret.api@silverline.example.com",
            username="desk.ret.api",
            password_hash=pw_hash,
            phone="+94770000905",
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
                        "employee_code": "TECH-901",
                        "employment_status": "ACTIVE",
                    },
                    {
                        "technician_id": tech2_id,
                        "user_id": tech2.user_id,
                        "employee_code": "TECH-902",
                        "employment_status": "ACTIVE",
                    },
                ]
            )
        )

        cust_id = uuid.uuid4()
        session.execute(
            insert(customer).values(
                customer_id=cust_id,
                customer_code="CUST-9001",
                full_name="Chamara Perera",
                phone_primary="+94773334455",
            )
        )
        sr_id = uuid.uuid4()
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number="SR-2026-9001",
                customer_id=cust_id,
                created_by_user_id=front_desk.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="Decoder and LNB check",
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
                        "job_number": "JOB-2026-9001",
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
                        "job_number": "JOB-2026-9002",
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
            sku="LNB-901",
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
        "manager2": manager2,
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
        app_name="Silverline ServiceFlow API (M6-07 Return Tests)",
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
def return_client(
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
    db_file = tmp_path / "m6_07_concurrency.db"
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
    tech_username: str = "tech1.ret.api",
    job_key: str = "job1_id",
    qty: str = "6.000",
) -> dict[str, object]:
    tech_h = _login_headers(client, tech_username)
    mgr_h = _login_headers(client, "mgr.ret.api")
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


def test_full_m602_to_m607_lifecycle_good_restocks_and_damaged_does_not(
    return_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    issued = _issue_batch_via_api(return_client, seeded_env, qty="6.000")
    part_issue_id = issued["part_issue_id"]
    issue_item_id = issued["items"][0]["issue_item_id"]
    tech_h = _login_headers(return_client, "tech1.ret.api")
    mgr_h = _login_headers(return_client, "mgr.ret.api")
    part_id = seeded_env["part_lnb"].part_id  # type: ignore[attr-defined]
    shop_id = seeded_env["shop"].stock_location_id  # type: ignore[attr-defined]

    # Consume 1.000 via M6-06 -> outstanding 5.000; SHOP remains 14.000
    cons = return_client.post(
        "/api/v1/part-consumptions",
        headers=tech_h,
        json={"issue_item_id": issue_item_id, "consumed_quantity": "1.000"},
    )
    assert cons.status_code == 201

    # Returnable summary shows 5.000 outstanding
    ret_sum = return_client.get(
        f"/api/v1/part-returns/issues/{part_issue_id}/returnable",
        headers=tech_h,
    )
    assert ret_sum.status_code == 200
    assert ret_sum.json()["is_eligible_for_return"] is True
    assert ret_sum.json()["items"][0]["outstanding_quantity"] == "5.000"

    # Submit mixed GOOD (2.000) + DAMAGED (1.500) + DEFECTIVE (1.500) return -> 0.000 outstanding
    ret = return_client.post(
        "/api/v1/part-returns",
        headers=tech_h,
        json={
            "part_issue_id": part_issue_id,
            "received_by_user_id": str(seeded_env["manager2"].user_id),  # type: ignore[attr-defined]
            "notes": "Mixed unused and damaged return",
            "reference_code": "RET-API-01",
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "2.000",
                    "item_condition": "GOOD",
                    "notes": "Unused sealed",
                },
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.500",
                    "item_condition": "DAMAGED",
                    "notes": "Bent mount",
                },
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.500",
                    "item_condition": "DEFECTIVE",
                    "notes": "No signal",
                },
            ],
        },
    )
    assert ret.status_code == 201
    body = ret.json()
    assert body["received_by_user_id"] == str(seeded_env["manager2"].user_id)  # type: ignore[attr-defined]
    assert body["received_by_user_name"] == "Saman Manager"
    by_cond = {item["item_condition"]: item for item in body["items"]}
    assert by_cond["GOOD"]["restocked_to_shop"] is True
    assert by_cond["GOOD"]["movement_type"] == "RETURN"
    assert by_cond["GOOD"]["shop_balance_after"] == "16.000"
    assert by_cond["DAMAGED"]["restocked_to_shop"] is False
    assert by_cond["DAMAGED"]["movement_type"] == "DAMAGE"
    assert by_cond["DAMAGED"]["shop_balance_after"] is None
    assert by_cond["DEFECTIVE"]["restocked_to_shop"] is False
    assert by_cond["DEFECTIVE"]["movement_type"] == "DAMAGE"
    assert by_cond["DEFECTIVE"]["outstanding_quantity"] == "0.000"

    # Verify SHOP stock balance via M6-02 API is 16.000 (20 - 6 issued + 2 GOOD only!)
    bal = return_client.get(
        f"/api/v1/stock-balances/parts/{part_id}/locations/{shop_id}",
        headers=mgr_h,
    )
    assert bal.status_code == 200
    assert bal.json()["quantity_on_hand"] == "16.000"

    # M6-06 outstanding endpoint also reports 0.000
    m606_out = return_client.get(
        f"/api/v1/part-consumptions/issue-items/{issue_item_id}/outstanding",
        headers=tech_h,
    )
    assert m606_out.status_code == 200
    assert m606_out.json()["outstanding_quantity"] == "0.000"
    assert m606_out.json()["total_returned_quantity"] == "5.000"

    # Both Technician (own) and Manager (all) can list & retrieve detail
    for headers in (tech_h, mgr_h):
        lst = return_client.get(
            f"/api/v1/part-returns?part_issue_id={part_issue_id}&item_condition=DAMAGED",
            headers=headers,
        )
        assert lst.status_code == 200
        assert lst.json()["total"] == 1

        det = return_client.get(
            f"/api/v1/part-returns/{body['part_return_id']}",
            headers=headers,
        )
        assert det.status_code == 200
        assert len(det.json()["items"]) == 3


def test_rbac_idor_and_validation_matrix(
    return_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    issued = _issue_batch_via_api(return_client, seeded_env, qty="5.000")
    part_issue_id = issued["part_issue_id"]
    issue_item_id = issued["items"][0]["issue_item_id"]
    tech1_h = _login_headers(return_client, "tech1.ret.api")
    tech2_h = _login_headers(return_client, "tech2.ret.api")
    mgr_h = _login_headers(return_client, "mgr.ret.api")
    desk_h = _login_headers(return_client, "desk.ret.api")

    sample = {
        "part_issue_id": part_issue_id,
        "items": [
            {
                "issue_item_id": issue_item_id,
                "returned_quantity": "1.000",
                "item_condition": "GOOD",
            }
        ],
    }

    # Unauthenticated -> 401
    assert return_client.post("/api/v1/part-returns", json=sample).status_code == 401
    assert return_client.get("/api/v1/part-returns").status_code == 401
    assert return_client.get(f"/api/v1/part-returns/{uuid.uuid4()}").status_code == 401
    assert (
        return_client.get(f"/api/v1/part-returns/issues/{part_issue_id}/returnable").status_code
        == 401
    )

    # Manager-only cannot POST (403) but CAN view (200)
    assert return_client.post("/api/v1/part-returns", headers=mgr_h, json=sample).status_code == 403
    assert return_client.get("/api/v1/part-returns", headers=mgr_h).status_code == 200

    # Front Desk rejected on both POST & GET (403)
    assert (
        return_client.post("/api/v1/part-returns", headers=desk_h, json=sample).status_code == 403
    )
    assert return_client.get("/api/v1/part-returns", headers=desk_h).status_code == 403

    # Tech1 records a return
    r1 = return_client.post("/api/v1/part-returns", headers=tech1_h, json=sample)
    assert r1.status_code == 201
    r1_id = r1.json()["part_return_id"]

    # Tech2 cannot return on Tech1's issue (403), cannot view Tech1's return/returnable (404),
    # and cannot filter by tech1_id (403)
    cross_post = return_client.post("/api/v1/part-returns", headers=tech2_h, json=sample)
    assert cross_post.status_code == 403
    assert cross_post.json()["code"] == "PART_ISSUE_NOT_OWNED_BY_TECHNICIAN"

    assert return_client.get(f"/api/v1/part-returns/{r1_id}", headers=tech2_h).status_code == 404
    assert (
        return_client.get(
            f"/api/v1/part-returns/issues/{part_issue_id}/returnable", headers=tech2_h
        ).status_code
        == 404
    )
    cross_filter = return_client.get(
        f"/api/v1/part-returns?technician_id={seeded_env['tech1_id']}",
        headers=tech2_h,
    )
    assert cross_filter.status_code == 403
    assert cross_filter.json()["code"] == "CROSS_TECHNICIAN_ACCESS_FORBIDDEN"

    # Missing IDs -> 404
    missing_id = uuid.uuid4()
    assert (
        return_client.post(
            "/api/v1/part-returns",
            headers=tech1_h,
            json={**sample, "part_issue_id": str(missing_id)},
        ).status_code
        == 404
    )
    assert (
        return_client.get(f"/api/v1/part-returns/{missing_id}", headers=tech1_h).status_code == 404
    )
    assert (
        return_client.get(
            f"/api/v1/part-returns/issues/{missing_id}/returnable", headers=tech1_h
        ).status_code
        == 404
    )

    # Validation errors -> 422: bad qty, invalid condition, dup pair, forged field, bad notes/ref
    for bad_payload in (
        {
            "part_issue_id": part_issue_id,
            "items": [
                {"issue_item_id": issue_item_id, "returned_quantity": "0", "item_condition": "GOOD"}
            ],
        },
        {
            "part_issue_id": part_issue_id,
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "-1",
                    "item_condition": "GOOD",
                }
            ],
        },
        {
            "part_issue_id": part_issue_id,
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.1234",
                    "item_condition": "GOOD",
                }
            ],
        },
        {
            "part_issue_id": part_issue_id,
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": True,
                    "item_condition": "GOOD",
                }
            ],
        },
        {
            "part_issue_id": part_issue_id,
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.000",
                    "item_condition": "SCRAP",
                }
            ],
        },
        {
            "part_issue_id": part_issue_id,
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.000",
                    "item_condition": "GOOD",
                },
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.000",
                    "item_condition": "GOOD",
                },
            ],
        },
        {**sample, "returned_by_technician_id": str(seeded_env["tech2_id"])},
        {**sample, "notes": "[REF:FORGED] note"},
        {**sample, "notes": "bad\x00note"},
        {**sample, "reference_code": "BAD[REF]"},
        {"part_issue_id": part_issue_id, "items": []},
    ):
        resp = return_client.post("/api/v1/part-returns", headers=tech1_h, json=bad_payload)
        assert resp.status_code == 422


def test_api_business_errors_filters_pagination_and_dual_role(
    return_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> None:
    issued1 = _issue_batch_via_api(
        return_client, seeded_env, tech_username="tech1.ret.api", job_key="job1_id", qty="4.000"
    )
    issued2 = _issue_batch_via_api(
        return_client, seeded_env, tech_username="tech2.ret.api", job_key="job2_id", qty="3.000"
    )
    tech1_h = _login_headers(return_client, "tech1.ret.api")
    tech2_h = _login_headers(return_client, "tech2.ret.api")
    mgr_h = _login_headers(return_client, "mgr.ret.api")

    issue1_id = issued1["part_issue_id"]
    item1_id = issued1["items"][0]["issue_item_id"]
    issue2_id = issued2["part_issue_id"]
    item2_id = issued2["items"][0]["issue_item_id"]

    # Non-manager receiving user -> 422 INVALID_RECEIVING_USER
    r_bad_recv = return_client.post(
        "/api/v1/part-returns",
        headers=tech1_h,
        json={
            "part_issue_id": issue1_id,
            "received_by_user_id": str(seeded_env["front_desk"].user_id),  # type: ignore[attr-defined]
            "items": [
                {"issue_item_id": item1_id, "returned_quantity": "1.000", "item_condition": "GOOD"}
            ],
        },
    )
    assert r_bad_recv.status_code == 422
    assert r_bad_recv.json()["code"] == "INVALID_RECEIVING_USER"

    # Over-return -> 422 RETURNED_QUANTITY_EXCEEDS_OUTSTANDING
    r_over = return_client.post(
        "/api/v1/part-returns",
        headers=tech1_h,
        json={
            "part_issue_id": issue1_id,
            "items": [
                {"issue_item_id": item1_id, "returned_quantity": "4.001", "item_condition": "GOOD"}
            ],
        },
    )
    assert r_over.status_code == 422
    assert r_over.json()["code"] == "RETURNED_QUANTITY_EXCEEDS_OUTSTANDING"

    # Duplicate reference_code -> 409 DUPLICATE_PART_RETURN
    r1 = return_client.post(
        "/api/v1/part-returns",
        headers=tech1_h,
        json={
            "part_issue_id": issue1_id,
            "reference_code": "RET-DUP-01",
            "items": [
                {"issue_item_id": item1_id, "returned_quantity": "1.500", "item_condition": "GOOD"}
            ],
        },
    )
    assert r1.status_code == 201
    r_dup = return_client.post(
        "/api/v1/part-returns",
        headers=tech1_h,
        json={
            "part_issue_id": issue1_id,
            "reference_code": "ret-dup-01",
            "items": [
                {"issue_item_id": item1_id, "returned_quantity": "1.000", "item_condition": "GOOD"}
            ],
        },
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["code"] == "DUPLICATE_PART_RETURN"

    # Exhaust remaining 2.500 then retry -> 409 NO_OUTSTANDING_QUANTITY
    r2 = return_client.post(
        "/api/v1/part-returns",
        headers=tech1_h,
        json={
            "part_issue_id": issue1_id,
            "items": [
                {
                    "issue_item_id": item1_id,
                    "returned_quantity": "2.500",
                    "item_condition": "DAMAGED",
                }
            ],
        },
    )
    assert r2.status_code == 201
    r_zero = return_client.post(
        "/api/v1/part-returns",
        headers=tech1_h,
        json={
            "part_issue_id": issue1_id,
            "items": [
                {"issue_item_id": item1_id, "returned_quantity": "0.500", "item_condition": "GOOD"}
            ],
        },
    )
    assert r_zero.status_code == 409
    assert r_zero.json()["code"] == "NO_OUTSTANDING_QUANTITY"

    # Tech2 returns 1.000 DEFECTIVE on job2
    r3 = return_client.post(
        "/api/v1/part-returns",
        headers=tech2_h,
        json={
            "part_issue_id": issue2_id,
            "items": [
                {
                    "issue_item_id": item2_id,
                    "returned_quantity": "1.000",
                    "item_condition": "DEFECTIVE",
                }
            ],
        },
    )
    assert r3.status_code == 201

    # Manager filters by job_id, issue_item_id, technician_id, item_condition, and pagination
    by_job = return_client.get(
        f"/api/v1/part-returns?job_id={seeded_env['job2_id']}", headers=mgr_h
    )
    assert by_job.status_code == 200
    assert by_job.json()["total"] == 1

    by_cond = return_client.get("/api/v1/part-returns?item_condition=DEFECTIVE", headers=mgr_h)
    assert by_cond.status_code == 200
    assert by_cond.json()["total"] == 1

    by_tech_paged = return_client.get(
        f"/api/v1/part-returns?technician_id={seeded_env['tech1_id']}&page=1&page_size=1",
        headers=mgr_h,
    )
    assert by_tech_paged.status_code == 200
    assert by_tech_paged.json()["total"] == 2
    assert len(by_tech_paged.json()["items"]) == 1

    # Closed job rejects further returns -> 422 JOB_NOT_ELIGIBLE_FOR_RETURN
    with sqlite_session_factory() as session:
        session.execute(
            update(service_job)
            .where(service_job.c.job_id == seeded_env["job2_id"])
            .values(current_status="CLOSED")
        )
        session.commit()
    r_closed = return_client.post(
        "/api/v1/part-returns",
        headers=tech2_h,
        json={
            "part_issue_id": issue2_id,
            "items": [
                {"issue_item_id": item2_id, "returned_quantity": "1.000", "item_condition": "GOOD"}
            ],
        },
    )
    assert r_closed.status_code == 422
    assert r_closed.json()["code"] == "JOB_NOT_ELIGIBLE_FOR_RETURN"

    # Dual-role MANAGER + TECHNICIAN can record own return AND view all returns
    with sqlite_session_factory() as session:
        dual_user = SqlAlchemyStaffUserRepository(session).create(
            full_name="Dual Role Lead",
            email="dual.ret@silverline.example.com",
            username="dual.ret",
            password_hash=hash_password(TEST_STAFF_PASSWORD),
            phone="+94770000909",
            roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
            is_active=True,
        )
        dual_tech_id = uuid.uuid4()
        session.execute(
            insert(technician).values(
                technician_id=dual_tech_id,
                user_id=dual_user.user_id,
                employee_code="TECH-999",
                employment_status="ACTIVE",
            )
        )
        session.execute(
            update(service_job)
            .where(service_job.c.job_id == seeded_env["job2_id"])
            .values(current_status="IN_PROGRESS")
        )
        session.execute(
            insert(technician_assignment).values(
                assignment_id=uuid.uuid4(),
                job_id=seeded_env["job2_id"],
                technician_id=dual_tech_id,
                assigned_by_user_id=seeded_env["manager"].user_id,  # type: ignore[attr-defined]
                assignment_role="ASSISTANT",
                assignment_status="ACTIVE",
                assigned_at=datetime.now(UTC),
            )
        )
        session.commit()

    dual_issued = _issue_batch_via_api(
        return_client, seeded_env, tech_username="dual.ret", job_key="job2_id", qty="2.000"
    )
    dual_h = _login_headers(return_client, "dual.ret")
    dual_ret = return_client.post(
        "/api/v1/part-returns",
        headers=dual_h,
        json={
            "part_issue_id": dual_issued["part_issue_id"],
            "items": [
                {
                    "issue_item_id": dual_issued["items"][0]["issue_item_id"],
                    "returned_quantity": "1.000",
                    "item_condition": "GOOD",
                }
            ],
        },
    )
    assert dual_ret.status_code == 201
    dual_list = return_client.get("/api/v1/part-returns", headers=dual_h)
    assert dual_list.status_code == 200
    assert dual_list.json()["total"] == 4


def test_concurrent_over_return_and_duplicate_reference_code(tmp_path: Path) -> None:
    """Concurrent over-return -> [201, 422]; concurrent duplicate ref_code -> [201, 409]."""
    with _file_sqlite_env(tmp_path) as (client, factory, env):
        issued = _issue_batch_via_api(client, env, qty="5.000")
        part_issue_id = issued["part_issue_id"]
        issue_item_id = issued["items"][0]["issue_item_id"]
        tech_h = _login_headers(client, "tech1.ret.api")

        # 1. Two concurrent 4.000 returns against 5.000 issued -> [201, 422]
        payload_over = {
            "part_issue_id": part_issue_id,
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "4.000",
                    "item_condition": "GOOD",
                }
            ],
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(client.post, "/api/v1/part-returns", headers=tech_h, json=payload_over)
            f2 = pool.submit(client.post, "/api/v1/part-returns", headers=tech_h, json=payload_over)
            r1, r2 = f1.result(), f2.result()
        assert sorted([r1.status_code, r2.status_code]) == [201, 422]
        loser = r1 if r1.status_code == 422 else r2
        assert loser.json()["code"] == "RETURNED_QUANTITY_EXCEEDS_OUTSTANDING"

        # 2. Two concurrent 1.000 returns with same reference_code -> [201, 409]
        payload_dup = {
            "part_issue_id": part_issue_id,
            "reference_code": "RET-RACE-01",
            "items": [
                {
                    "issue_item_id": issue_item_id,
                    "returned_quantity": "1.000",
                    "item_condition": "DAMAGED",
                }
            ],
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            fa = pool.submit(client.post, "/api/v1/part-returns", headers=tech_h, json=payload_dup)
            fb = pool.submit(client.post, "/api/v1/part-returns", headers=tech_h, json=payload_dup)
            ra, rb = fa.result(), fb.result()
        assert sorted([ra.status_code, rb.status_code]) == [201, 409]
        loser2 = ra if ra.status_code == 409 else rb
        assert loser2.json()["code"] == "DUPLICATE_PART_RETURN"

        with factory() as session:
            assert session.execute(select(func.count()).select_from(part_return)).scalar_one() == 2
            assert (
                session.execute(select(func.count()).select_from(part_return_item)).scalar_one()
                == 2
            )
            assert (
                session.execute(
                    select(func.count())
                    .select_from(stock_movement)
                    .where(stock_movement.c.movement_type.in_(["RETURN", "DAMAGE"]))
                ).scalar_one()
                == 2
            )
            assert (
                session.execute(
                    select(func.count())
                    .select_from(AuditLog)
                    .where(AuditLog.action_type == "PART_RETURNED")
                ).scalar_one()
                == 2
            )


def test_openapi_exposes_part_return_endpoints(return_client: TestClient) -> None:
    spec = return_client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/api/v1/part-returns" in paths
    assert "post" in paths["/api/v1/part-returns"]
    assert "get" in paths["/api/v1/part-returns"]
    assert "/api/v1/part-returns/{part_return_id}" in paths
    assert "get" in paths["/api/v1/part-returns/{part_return_id}"]
    assert "/api/v1/part-returns/issues/{part_issue_id}/returnable" in paths
    assert "get" in paths["/api/v1/part-returns/issues/{part_issue_id}/returnable"]
