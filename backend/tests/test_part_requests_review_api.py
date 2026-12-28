"""End-to-end API and concurrency tests for M6-04 Manager parts request review."""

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
    stock_balance,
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


def _seed_session_factory(factory: sessionmaker[Session]) -> dict[str, object]:
    with factory() as session:
        role_repo = SqlAlchemyRoleRepository(session)
        for role_def in STANDARD_ROLE_DEFINITIONS:
            role_repo.ensure_role(role_def.role_name, role_def.description)

        user_repo = SqlAlchemyStaffUserRepository(session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)

        manager = user_repo.create(
            full_name="Amal Perera",
            email="manager@silverline.example.com",
            username="manager.user",
            password_hash=pw_hash,
            phone="+94770000201",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        manager2 = user_repo.create(
            full_name="Sunil Fernando",
            email="manager2@silverline.example.com",
            username="manager2.user",
            password_hash=pw_hash,
            phone="+94770000202",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech1 = user_repo.create(
            full_name="Kasun Silva",
            email="tech1@silverline.example.com",
            username="tech1.user",
            password_hash=pw_hash,
            phone="+94770000203",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        front_desk = user_repo.create(
            full_name="Nimali Desk",
            email="desk@silverline.example.com",
            username="desk.user",
            password_hash=pw_hash,
            phone="+94770000204",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )
        dual_role = user_repo.create(
            full_name="Dinesh Lead",
            email="dual@silverline.example.com",
            username="dual.user",
            password_hash=pw_hash,
            phone="+94770000205",
            roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
            is_active=True,
        )

        tech1_id = uuid.uuid4()
        dual_tech_id = uuid.uuid4()
        session.execute(
            insert(technician).values(
                [
                    {
                        "technician_id": tech1_id,
                        "user_id": tech1.user_id,
                        "employee_code": "TECH-301",
                        "employment_status": "ACTIVE",
                    },
                    {
                        "technician_id": dual_tech_id,
                        "user_id": dual_role.user_id,
                        "employee_code": "TECH-302",
                        "employment_status": "ACTIVE",
                    },
                ]
            )
        )

        cust_id = uuid.uuid4()
        session.execute(
            insert(customer).values(
                customer_id=cust_id,
                customer_code="CUST-3001",
                full_name="Nuwan Jayasinghe",
                phone_primary="+94775551122",
            )
        )
        sr_id = uuid.uuid4()
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number="SR-2026-3001",
                customer_id=cust_id,
                created_by_user_id=front_desk.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="Dish alignment & LNB replacement",
                request_status="CONVERTED",
            )
        )

        job_tech1 = uuid.uuid4()
        job_dual = uuid.uuid4()
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                [
                    {
                        "job_id": job_tech1,
                        "job_number": "JOB-2026-3001",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "DTV_REPAIR",
                        "service_mode": "ON_SITE",
                        "priority": "HIGH",
                        "current_status": "IN_PROGRESS",
                        "received_at": now,
                    },
                    {
                        "job_id": job_dual,
                        "job_number": "JOB-2026-3002",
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
                        "job_id": job_tech1,
                        "technician_id": tech1_id,
                        "assigned_by_user_id": manager.user_id,
                        "assignment_role": "PRIMARY",
                        "assignment_status": "ACTIVE",
                        "assigned_at": now,
                    },
                    {
                        "assignment_id": uuid.uuid4(),
                        "job_id": job_dual,
                        "technician_id": dual_tech_id,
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
            sku="LNB-301",
            part_name="Ku-Band LNB",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )
        part_cable = part_repo.create(
            sku="CBL-302",
            part_name="RG6 Cable",
            unit_of_measure="MTR",
            reorder_level=Decimal("20.000"),
        )

        loc_repo = SqlAlchemyStockLocationRepository(session)
        bal_repo = SqlAlchemyStockBalanceRepository(session)
        shop = loc_repo.create(location_name="Common Shop Store")
        bal_repo.record_opening_stock(
            part_id=part_lnb.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("40.000"),
            performed_by_user_id=manager.user_id,
            reference_note="Opening LNB stock",
        )
        bal_repo.record_opening_stock(
            part_id=part_cable.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("100.000"),
            performed_by_user_id=manager.user_id,
            reference_note="Opening cable stock",
        )

    return {
        "manager": manager,
        "manager2": manager2,
        "tech1": tech1,
        "front_desk": front_desk,
        "dual_role": dual_role,
        "tech1_id": tech1_id,
        "dual_tech_id": dual_tech_id,
        "job_tech1": job_tech1,
        "job_dual": job_dual,
        "part_lnb": part_lnb,
        "part_cable": part_cable,
        "shop": shop,
    }


def _make_app(factory: sessionmaker[Session]):
    settings = Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (M6-04 Review Tests)",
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
    return _seed_session_factory(sqlite_session_factory)


@pytest.fixture()
def review_client(
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> Iterator[TestClient]:
    app = _make_app(sqlite_session_factory)
    with TestClient(app) as client:
        yield client


@contextmanager
def _file_sqlite_review_env(
    tmp_path: Path,
) -> Iterator[tuple[TestClient, sessionmaker[Session], dict[str, object]]]:
    db_file = tmp_path / "m6_04_concurrency.db"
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
    env = _seed_session_factory(factory)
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


def _create_sample_request(
    client: TestClient,
    env: dict[str, object],
    *,
    username: str = "tech1.user",
    job_key: str = "job_tech1",
) -> dict[str, object]:
    headers = _login_headers(client, username)
    resp = client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": str(env[job_key]),
            "items": [
                {
                    "part_id": str(env["part_lnb"].part_id),  # type: ignore[attr-defined]
                    "requested_quantity": "2.000",
                    "notes": "Main dish LNB",
                },
                {
                    "part_id": str(env["part_cable"].part_id),  # type: ignore[attr-defined]
                    "requested_quantity": "12.500",
                    "notes": "Replacement drop cable",
                },
            ],
        },
    )
    assert resp.status_code == 201
    return resp.json()


def test_manager_review_queue_detail_and_authorization_matrix(
    review_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    created = _create_sample_request(review_client, seeded_env)
    req_id = created["part_request_id"]
    review_payload = {
        "items": [
            {
                "request_item_id": item["request_item_id"],
                "decision": "APPROVE",
                "approved_quantity": item["requested_quantity"],
            }
            for item in created["items"]  # type: ignore[union-attr]
        ],
        "review_note": "Approved",
    }

    # Unauthenticated -> 401 on all 3 Manager endpoints
    assert review_client.get("/api/v1/part-requests/review-queue").status_code == 401
    assert review_client.get(f"/api/v1/part-requests/review-queue/{req_id}").status_code == 401
    assert (
        review_client.post(
            f"/api/v1/part-requests/{req_id}/review", json=review_payload
        ).status_code
        == 401
    )

    # Technician & Front Desk -> 403 on all 3 Manager endpoints
    for username in ("tech1.user", "desk.user"):
        headers = _login_headers(review_client, username)
        assert (
            review_client.get("/api/v1/part-requests/review-queue", headers=headers).status_code
            == 403
        )
        assert (
            review_client.get(
                f"/api/v1/part-requests/review-queue/{req_id}", headers=headers
            ).status_code
            == 403
        )
        assert (
            review_client.post(
                f"/api/v1/part-requests/{req_id}/review",
                headers=headers,
                json=review_payload,
            ).status_code
            == 403
        )

    # Manager lists queue with filters & views full detail including job & technician info
    mgr_headers = _login_headers(review_client, "manager.user")
    queue_resp = review_client.get(
        f"/api/v1/part-requests/review-queue?request_status=PENDING&technician_id={seeded_env['tech1_id']}",
        headers=mgr_headers,
    )
    assert queue_resp.status_code == 200
    queue_body = queue_resp.json()
    assert queue_body["total"] == 1
    assert queue_body["items"][0]["part_request_id"] == req_id
    assert queue_body["items"][0]["job_number"] == "JOB-2026-3001"
    assert queue_body["items"][0]["requested_by_technician_employee_code"] == "TECH-301"
    assert queue_body["items"][0]["requested_by_technician_name"] == "Kasun Silva"
    assert len(queue_body["items"][0]["items"]) == 2

    detail_resp = review_client.get(
        f"/api/v1/part-requests/review-queue/{req_id}",
        headers=mgr_headers,
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["part_request_id"] == req_id

    # Missing request -> 404
    missing_resp = review_client.get(
        f"/api/v1/part-requests/review-queue/{uuid.uuid4()}",
        headers=mgr_headers,
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == "PART_REQUEST_NOT_FOUND"


def test_manager_full_partial_mixed_reject_and_stock_isolation(
    review_client: TestClient,
    seeded_env: dict[str, object],
    sqlite_session_factory: sessionmaker[Session],
) -> None:
    mgr_headers = _login_headers(review_client, "manager.user")
    tech_headers = _login_headers(review_client, "tech1.user")

    # 1. Full approval
    req_full = _create_sample_request(review_client, seeded_env)
    resp_full = review_client.post(
        f"/api/v1/part-requests/{req_full['part_request_id']}/review",
        headers=mgr_headers,
        json={
            "review_note": "Full approval granted",
            "items": [
                {
                    "request_item_id": item["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": item["requested_quantity"],
                }
                for item in req_full["items"]  # type: ignore[union-attr]
            ],
        },
    )
    assert resp_full.status_code == 200
    body_full = resp_full.json()
    assert body_full["request_status"] == "APPROVED"
    assert body_full["reviewed_by_user_id"] == str(seeded_env["manager"].user_id)  # type: ignore[attr-defined]
    assert body_full["reviewed_at"] is not None
    assert body_full["review_note"] == "Full approval granted"

    # Technician sees updated status on their own M6-03 status endpoint
    tech_status = review_client.get(
        f"/api/v1/part-requests/{req_full['part_request_id']}/status",
        headers=tech_headers,
    )
    assert tech_status.status_code == 200
    assert tech_status.json()["request_status"] == "APPROVED"

    # 2. Mixed decision + partial approval -> PARTIALLY_APPROVED
    req_mixed = _create_sample_request(review_client, seeded_env)
    items_mixed = req_mixed["items"]
    resp_mixed = review_client.post(
        f"/api/v1/part-requests/{req_mixed['part_request_id']}/review",
        headers=mgr_headers,
        json={
            "review_note": "Cable partially approved; LNB rejected",
            "items": [
                {
                    "request_item_id": items_mixed[0]["request_item_id"],  # type: ignore[index]
                    "decision": "APPROVE",
                    "approved_quantity": "8.250",
                },
                {
                    "request_item_id": items_mixed[1]["request_item_id"],  # type: ignore[index]
                    "decision": "REJECT",
                },
            ],
        },
    )
    assert resp_mixed.status_code == 200
    body_mixed = resp_mixed.json()
    assert body_mixed["request_status"] == "PARTIALLY_APPROVED"
    assert body_mixed["items"][0]["item_status"] == "PARTIALLY_APPROVED"
    assert body_mixed["items"][0]["approved_quantity"] == "8.250"
    assert body_mixed["items"][1]["item_status"] == "REJECTED"
    assert body_mixed["items"][1]["approved_quantity"] == "0.000"

    # 3. Full rejection
    req_rej = _create_sample_request(review_client, seeded_env)
    resp_rej = review_client.post(
        f"/api/v1/part-requests/{req_rej['part_request_id']}/review",
        headers=mgr_headers,
        json={
            "review_note": "Job scope revised",
            "items": [
                {
                    "request_item_id": item["request_item_id"],
                    "decision": "REJECT",
                    "approved_quantity": "0.000",
                }
                for item in req_rej["items"]  # type: ignore[union-attr]
            ],
        },
    )
    assert resp_rej.status_code == 200
    assert resp_rej.json()["request_status"] == "REJECTED"

    # Verify stock balances untouched and zero movements created by M6-04
    with sqlite_session_factory() as session:
        lnb_qty = session.execute(
            select(stock_balance.c.quantity_on_hand).where(
                stock_balance.c.part_id == seeded_env["part_lnb"].part_id,  # type: ignore[attr-defined]
                stock_balance.c.stock_location_id == seeded_env["shop"].stock_location_id,  # type: ignore[attr-defined]
            )
        ).scalar_one()
        cbl_qty = session.execute(
            select(stock_balance.c.quantity_on_hand).where(
                stock_balance.c.part_id == seeded_env["part_cable"].part_id,  # type: ignore[attr-defined]
                stock_balance.c.stock_location_id == seeded_env["shop"].stock_location_id,  # type: ignore[attr-defined]
            )
        ).scalar_one()
        movement_count = session.execute(
            select(func.count()).select_from(stock_movement)
        ).scalar_one()

    assert Decimal(lnb_qty) == Decimal("40.000")
    assert Decimal(cbl_qty) == Decimal("100.000")
    assert movement_count == 2  # Only the two initial opening-stock RECEIPT rows


def test_review_validation_errors_and_forged_reviewer_identity_rejected(
    review_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    mgr_headers = _login_headers(review_client, "manager.user")
    created = _create_sample_request(review_client, seeded_env)
    req_id = created["part_request_id"]
    item0, item1 = created["items"][0], created["items"][1]  # type: ignore[index]

    # Approved quantity exceeds requested quantity
    r_exceed = review_client.post(
        f"/api/v1/part-requests/{req_id}/review",
        headers=mgr_headers,
        json={
            "items": [
                {
                    "request_item_id": item0["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": "99.000",
                },
                {
                    "request_item_id": item1["request_item_id"],
                    "decision": "REJECT",
                },
            ]
        },
    )
    assert r_exceed.status_code == 422
    assert r_exceed.json()["code"] == "APPROVED_QUANTITY_EXCEEDS_REQUESTED"

    # Invalid quantities: negative, zero on APPROVE, >3 decimal places, NaN, Infinity, bool, text
    bad_values = ["-1.000", "0.000", "1.1234", "NaN", "Infinity", True, "abc"]
    for bad in bad_values:
        r_bad = review_client.post(
            f"/api/v1/part-requests/{req_id}/review",
            headers=mgr_headers,
            json={
                "items": [
                    {
                        "request_item_id": item0["request_item_id"],
                        "decision": "APPROVE",
                        "approved_quantity": bad,
                    },
                    {
                        "request_item_id": item1["request_item_id"],
                        "decision": "REJECT",
                    },
                ]
            },
        )
        assert r_bad.status_code == 422

    # Non-zero approved_quantity with REJECT
    r_rej_nonzero = review_client.post(
        f"/api/v1/part-requests/{req_id}/review",
        headers=mgr_headers,
        json={
            "items": [
                {
                    "request_item_id": item0["request_item_id"],
                    "decision": "REJECT",
                    "approved_quantity": "1.000",
                },
                {
                    "request_item_id": item1["request_item_id"],
                    "decision": "REJECT",
                },
            ]
        },
    )
    assert r_rej_nonzero.status_code == 422

    # Forged reviewed_by_user_id / reviewed_at / request_status rejected by extra="forbid"
    r_forged = review_client.post(
        f"/api/v1/part-requests/{req_id}/review",
        headers=mgr_headers,
        json={
            "reviewed_by_user_id": str(seeded_env["manager2"].user_id),  # type: ignore[attr-defined]
            "items": [
                {
                    "request_item_id": item0["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": item0["requested_quantity"],
                },
                {
                    "request_item_id": item1["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": item1["requested_quantity"],
                },
            ],
        },
    )
    assert r_forged.status_code == 422
    assert r_forged.json()["code"] == "VALIDATION_ERROR"


def test_self_approval_forbidden_and_duplicate_review_conflict(
    review_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    # Dual-role Manager+Technician submits a request
    dual_req = _create_sample_request(
        review_client,
        seeded_env,
        username="dual.user",
        job_key="job_dual",
    )
    dual_headers = _login_headers(review_client, "dual.user")
    mgr_headers = _login_headers(review_client, "manager.user")
    payload = {
        "items": [
            {
                "request_item_id": item["request_item_id"],
                "decision": "APPROVE",
                "approved_quantity": item["requested_quantity"],
            }
            for item in dual_req["items"]  # type: ignore[union-attr]
        ]
    }

    # Self-approval blocked (BR-030)
    self_resp = review_client.post(
        f"/api/v1/part-requests/{dual_req['part_request_id']}/review",
        headers=dual_headers,
        json=payload,
    )
    assert self_resp.status_code == 403
    assert self_resp.json()["code"] == "SELF_APPROVAL_FORBIDDEN"

    # Another Manager approves -> 200 OK
    ok_resp = review_client.post(
        f"/api/v1/part-requests/{dual_req['part_request_id']}/review",
        headers=mgr_headers,
        json=payload,
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["request_status"] == "APPROVED"

    # Second review attempt -> 409 PART_REQUEST_ALREADY_REVIEWED
    dup_resp = review_client.post(
        f"/api/v1/part-requests/{dual_req['part_request_id']}/review",
        headers=mgr_headers,
        json={
            "items": [
                {"request_item_id": item["request_item_id"], "decision": "REJECT"}
                for item in dual_req["items"]  # type: ignore[union-attr]
            ]
        },
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["code"] == "PART_REQUEST_ALREADY_REVIEWED"


def test_concurrent_conflicting_reviews_allow_only_one_winner(tmp_path: Path) -> None:
    """Two Managers concurrently reviewing the same request: exactly one 200 and one 409."""
    with _file_sqlite_review_env(tmp_path) as (client, factory, env):
        created = _create_sample_request(client, env)
        req_id = created["part_request_id"]
        mgr1_headers = _login_headers(client, "manager.user")
        mgr2_headers = _login_headers(client, "manager2.user")

        approve_payload = {
            "review_note": "Manager 1 full approval",
            "items": [
                {
                    "request_item_id": item["request_item_id"],
                    "decision": "APPROVE",
                    "approved_quantity": item["requested_quantity"],
                }
                for item in created["items"]  # type: ignore[union-attr]
            ],
        }
        reject_payload = {
            "review_note": "Manager 2 full rejection",
            "items": [
                {
                    "request_item_id": item["request_item_id"],
                    "decision": "REJECT",
                }
                for item in created["items"]  # type: ignore[union-attr]
            ],
        }

        def _submit(headers: dict[str, str], payload: dict[str, object]):
            return client.post(
                f"/api/v1/part-requests/{req_id}/review",
                headers=headers,
                json=payload,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_submit, mgr1_headers, approve_payload)
            f2 = pool.submit(_submit, mgr2_headers, reject_payload)
            r1, r2 = f1.result(), f2.result()

        statuses = sorted([r1.status_code, r2.status_code])
        assert statuses == [200, 409]
        loser = r1 if r1.status_code == 409 else r2
        winner = r1 if r1.status_code == 200 else r2
        assert loser.json()["code"] == "PART_REQUEST_ALREADY_REVIEWED"
        assert winner.json()["request_status"] in {"APPROVED", "REJECTED"}

        with factory() as session:
            review_audits = session.execute(
                select(func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.action_type == "PART_REQUEST_REVIEWED",
                    AuditLog.entity_id == uuid.UUID(str(req_id)),
                )
            ).scalar_one()
        assert review_audits == 1


def test_openapi_exposes_manager_review_endpoints(review_client: TestClient) -> None:
    spec = review_client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/api/v1/part-requests/review-queue" in paths
    assert "get" in paths["/api/v1/part-requests/review-queue"]
    assert "/api/v1/part-requests/review-queue/{part_request_id}" in paths
    assert "get" in paths["/api/v1/part-requests/review-queue/{part_request_id}"]
    assert "/api/v1/part-requests/{part_request_id}/review" in paths
    assert "post" in paths["/api/v1/part-requests/{part_request_id}/review"]
