"""End-to-end API tests for M6-03 technician parts request creation and retrieval."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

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
    part_request,
    part_request_item,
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


@pytest.fixture()
def sqlite_session_factory() -> Iterator[sessionmaker[Session]]:
    """Create an isolated SQLite database with foreign keys enabled."""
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
    """Seed roles, staff accounts, technicians, parts, jobs, assignments, and opening stock."""
    with sqlite_session_factory() as session:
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
            phone="+94770000001",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech1 = user_repo.create(
            full_name="Kasun Silva",
            email="tech1@silverline.example.com",
            username="tech1.user",
            password_hash=pw_hash,
            phone="+94770000002",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        tech2 = user_repo.create(
            full_name="Ruwan Fernando",
            email="tech2@silverline.example.com",
            username="tech2.user",
            password_hash=pw_hash,
            phone="+94770000003",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        front_desk = user_repo.create(
            full_name="Nimali Jayawardena",
            email="desk@silverline.example.com",
            username="desk.user",
            password_hash=pw_hash,
            phone="+94770000004",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )
        dual_role = user_repo.create(
            full_name="Dinesh LeadTech",
            email="dual@silverline.example.com",
            username="dual.user",
            password_hash=pw_hash,
            phone="+94770000005",
            roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
            is_active=True,
        )

        tech1_id = uuid.uuid4()
        tech2_id = uuid.uuid4()
        dual_tech_id = uuid.uuid4()
        session.execute(
            insert(technician).values(
                [
                    {
                        "technician_id": tech1_id,
                        "user_id": tech1.user_id,
                        "employee_code": "TECH-101",
                        "employment_status": "ACTIVE",
                    },
                    {
                        "technician_id": tech2_id,
                        "user_id": tech2.user_id,
                        "employee_code": "TECH-102",
                        "employment_status": "ACTIVE",
                    },
                    {
                        "technician_id": dual_tech_id,
                        "user_id": dual_role.user_id,
                        "employee_code": "TECH-103",
                        "employment_status": "ACTIVE",
                    },
                ]
            )
        )

        cust_id = uuid.uuid4()
        session.execute(
            insert(customer).values(
                customer_id=cust_id,
                customer_code="CUST-1001",
                full_name="Chathura Bandara",
                phone_primary="+94779998877",
            )
        )
        sr_id = uuid.uuid4()
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number="SR-2026-1001",
                customer_id=cust_id,
                created_by_user_id=front_desk.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="LNB signal failure",
                request_status="CONVERTED",
            )
        )

        job_tech1_active = uuid.uuid4()
        job_tech1_second = uuid.uuid4()
        job_tech1_completed = uuid.uuid4()
        job_tech2_active = uuid.uuid4()
        job_dual_active = uuid.uuid4()

        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                [
                    {
                        "job_id": job_tech1_active,
                        "job_number": "JOB-2026-1001",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "DTV_REPAIR",
                        "service_mode": "ON_SITE",
                        "priority": "HIGH",
                        "current_status": "IN_PROGRESS",
                        "received_at": now,
                    },
                    {
                        "job_id": job_tech1_second,
                        "job_number": "JOB-2026-1002",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "MOBILE_REPAIR",
                        "service_mode": "IN_STORE",
                        "priority": "NORMAL",
                        "current_status": "ASSIGNED",
                        "received_at": now,
                    },
                    {
                        "job_id": job_tech1_completed,
                        "job_number": "JOB-2026-1003",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "MOBILE_REPAIR",
                        "service_mode": "IN_STORE",
                        "priority": "LOW",
                        "current_status": "COMPLETED",
                        "received_at": now,
                    },
                    {
                        "job_id": job_tech2_active,
                        "job_number": "JOB-2026-1004",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "FOUR_G_REPAIR",
                        "service_mode": "ON_SITE",
                        "priority": "URGENT",
                        "current_status": "ON_HOLD",
                        "received_at": now,
                    },
                    {
                        "job_id": job_dual_active,
                        "job_number": "JOB-2026-1005",
                        "request_id": sr_id,
                        "created_by_user_id": manager.user_id,
                        "job_type": "DTV_INSTALLATION",
                        "service_mode": "ON_SITE",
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
                        "job_id": job_tech1_active,
                        "technician_id": tech1_id,
                        "assigned_by_user_id": manager.user_id,
                        "assignment_role": "PRIMARY",
                        "assignment_status": "ACTIVE",
                        "assigned_at": now,
                    },
                    {
                        "assignment_id": uuid.uuid4(),
                        "job_id": job_tech1_second,
                        "technician_id": tech1_id,
                        "assigned_by_user_id": manager.user_id,
                        "assignment_role": "PRIMARY",
                        "assignment_status": "ACTIVE",
                        "assigned_at": now,
                    },
                    {
                        "assignment_id": uuid.uuid4(),
                        "job_id": job_tech1_completed,
                        "technician_id": tech1_id,
                        "assigned_by_user_id": manager.user_id,
                        "assignment_role": "PRIMARY",
                        "assignment_status": "ACTIVE",
                        "assigned_at": now,
                    },
                    {
                        "assignment_id": uuid.uuid4(),
                        "job_id": job_tech2_active,
                        "technician_id": tech2_id,
                        "assigned_by_user_id": manager.user_id,
                        "assignment_role": "PRIMARY",
                        "assignment_status": "ACTIVE",
                        "assigned_at": now,
                    },
                    {
                        "assignment_id": uuid.uuid4(),
                        "job_id": job_dual_active,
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
            sku="LNB-001",
            part_name="Universal Ku-Band LNB",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )
        part_cable = part_repo.create(
            sku="RG6-010",
            part_name="Coaxial Cable Roll",
            unit_of_measure="MTR",
            reorder_level=Decimal("50.000"),
        )
        part_inactive = part_repo.create(
            sku="OLD-999",
            part_name="Obsolete Decoder Board",
            unit_of_measure="PCS",
            reorder_level=Decimal("0.000"),
        )
        part_repo.update(part_inactive.part_id, {"is_active": False})

        loc_repo = SqlAlchemyStockLocationRepository(session)
        bal_repo = SqlAlchemyStockBalanceRepository(session)
        shop = loc_repo.create(location_name="Common Shop Store")
        bal_repo.record_opening_stock(
            part_id=part_lnb.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("25.000"),
            performed_by_user_id=manager.user_id,
            reference_note="Initial store stock",
        )

    return {
        "manager": manager,
        "tech1": tech1,
        "tech2": tech2,
        "front_desk": front_desk,
        "dual_role": dual_role,
        "tech1_id": tech1_id,
        "tech2_id": tech2_id,
        "dual_tech_id": dual_tech_id,
        "job_tech1_active": job_tech1_active,
        "job_tech1_second": job_tech1_second,
        "job_tech1_completed": job_tech1_completed,
        "job_tech2_active": job_tech2_active,
        "job_dual_active": job_dual_active,
        "part_lnb": part_lnb,
        "part_cable": part_cable,
        "part_inactive": part_inactive,
        "shop": shop,
    }


@pytest.fixture()
def api_client(
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> Iterator[TestClient]:
    """Provide a TestClient wired to SQLite-backed SQLAlchemy repositories."""
    settings = Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (Part Request Tests)",
        app_env="test",
        debug=False,
        database_url="postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
        cors_origins=["http://localhost:3000"],
        jwt_secret_key=TEST_JWT_SECRET,
        jwt_algorithm="HS256",
        jwt_access_token_expire_minutes=30,
    )
    revocation_store = InMemoryTokenRevocationStore()
    rate_limiter = InMemoryLoginRateLimiter(max_attempts=100, max_ip_attempts=200)
    failed_tracker = InMemoryFailedLoginTracker(max_attempts=50)

    def _override_db() -> Iterator[Session]:
        with sqlite_session_factory() as session:
            yield session

    app = create_application(settings=settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: rate_limiter
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: failed_tracker

    with TestClient(app) as client:
        yield client


def _login_headers(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert response.status_code == 200
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_create_part_request_single_and_multiple_parts_and_no_stock_change(
    api_client: TestClient,
    seeded_env: dict[str, object],
    sqlite_session_factory: sessionmaker[Session],
) -> None:
    headers = _login_headers(api_client, "tech1.user")
    part_lnb = seeded_env["part_lnb"]
    part_cable = seeded_env["part_cable"]
    job_id = seeded_env["job_tech1_active"]
    shop = seeded_env["shop"]

    # 1. Single-part request
    single_resp = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": str(job_id),
            "items": [
                {
                    "part_id": str(part_lnb.part_id),  # type: ignore[attr-defined]
                    "requested_quantity": "2.000",
                    "notes": "Primary LNB unit",
                }
            ],
        },
    )
    assert single_resp.status_code == 201
    single_body = single_resp.json()
    assert single_body["job_id"] == str(job_id)
    assert single_body["job_number"] == "JOB-2026-1001"
    assert single_body["job_type"] == "DTV_REPAIR"
    assert single_body["job_status"] == "IN_PROGRESS"
    assert single_body["requested_by_technician_id"] == str(seeded_env["tech1_id"])
    assert single_body["request_status"] == "PENDING"
    assert single_body["reviewed_by_user_id"] is None
    assert single_body["reviewed_at"] is None
    assert single_body["review_note"] is None
    assert single_body["requested_at"] is not None
    assert len(single_body["items"]) == 1
    assert single_body["items"][0]["requested_quantity"] == "2.000"
    assert single_body["items"][0]["approved_quantity"] == "0.000"
    assert single_body["items"][0]["item_status"] == "PENDING"
    assert single_body["items"][0]["notes"] == "Primary LNB unit"

    # 2. Multi-part request against same assigned job
    multi_resp = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": str(job_id),
            "items": [
                {
                    "part_id": str(part_lnb.part_id),  # type: ignore[attr-defined]
                    "requested_quantity": "1",
                },
                {
                    "part_id": str(part_cable.part_id),  # type: ignore[attr-defined]
                    "requested_quantity": "15.500",
                    "notes": "Outdoor drop cable",
                },
            ],
        },
    )
    assert multi_resp.status_code == 201
    multi_body = multi_resp.json()
    assert len(multi_body["items"]) == 2
    assert {item["sku"] for item in multi_body["items"]} == {"LNB-001", "RG6-010"}

    # 3. Verify stock balance untouched and no stock movement created by requests
    with sqlite_session_factory() as session:
        qty = session.execute(
            select(stock_balance.c.quantity_on_hand).where(
                stock_balance.c.part_id == part_lnb.part_id,  # type: ignore[attr-defined]
                stock_balance.c.stock_location_id == shop.stock_location_id,  # type: ignore[attr-defined]
            )
        ).scalar_one()
        movement_count = session.execute(
            select(func.count()).select_from(stock_movement)
        ).scalar_one()
        audit_count = session.execute(
            select(func.count())
            .select_from(AuditLog)
            .where(AuditLog.action_type == "PART_REQUEST_CREATED")
        ).scalar_one()

    assert Decimal(qty) == Decimal("25.000")
    assert movement_count == 1  # Only the initial opening-stock RECEIPT movement
    assert audit_count == 2


def test_validation_errors_on_request_creation(
    api_client: TestClient,
    seeded_env: dict[str, object],
    sqlite_session_factory: sessionmaker[Session],
) -> None:
    headers = _login_headers(api_client, "tech1.user")
    job_id = str(seeded_env["job_tech1_active"])
    part_id = str(seeded_env["part_lnb"].part_id)  # type: ignore[attr-defined]
    inactive_part_id = str(seeded_env["part_inactive"].part_id)  # type: ignore[attr-defined]

    # Empty items list
    resp_empty = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={"job_id": job_id, "items": []},
    )
    assert resp_empty.status_code == 422
    assert resp_empty.json()["code"] == "VALIDATION_ERROR"

    # Missing items key
    resp_missing_items = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={"job_id": job_id},
    )
    assert resp_missing_items.status_code == 422

    # Invalid part_id UUID
    resp_bad_part = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={"job_id": job_id, "items": [{"part_id": "not-a-uuid", "requested_quantity": "1"}]},
    )
    assert resp_bad_part.status_code == 422

    # Zero, negative, and >3 decimal places quantities
    for bad_qty in ("0", "0.000", "-1", "-0.250", "1.1234"):
        resp_qty = api_client.post(
            "/api/v1/part-requests",
            headers=headers,
            json={
                "job_id": job_id,
                "items": [{"part_id": part_id, "requested_quantity": bad_qty}],
            },
        )
        assert resp_qty.status_code == 422
        assert resp_qty.json()["code"] == "VALIDATION_ERROR"

    # Duplicate part_id in same request
    resp_dup = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": job_id,
            "items": [
                {"part_id": part_id, "requested_quantity": "1"},
                {"part_id": part_id, "requested_quantity": "2"},
            ],
        },
    )
    assert resp_dup.status_code == 422

    # Non-existent part_id (alongside valid part #1 -> atomic rollback!)
    resp_missing_part = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": job_id,
            "items": [
                {"part_id": part_id, "requested_quantity": "1"},
                {"part_id": str(uuid.uuid4()), "requested_quantity": "2"},
            ],
        },
    )
    assert resp_missing_part.status_code == 404
    assert resp_missing_part.json()["code"] == "PART_NOT_FOUND"

    # Inactive part (alongside valid part #1 -> atomic rollback!)
    resp_inactive = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": job_id,
            "items": [
                {"part_id": part_id, "requested_quantity": "1"},
                {"part_id": inactive_part_id, "requested_quantity": "1"},
            ],
        },
    )
    assert resp_inactive.status_code == 422
    assert resp_inactive.json()["code"] == "INACTIVE_PART"

    # Non-existent job
    resp_missing_job = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": str(uuid.uuid4()),
            "items": [{"part_id": part_id, "requested_quantity": "1"}],
        },
    )
    assert resp_missing_job.status_code == 404
    assert resp_missing_job.json()["code"] == "SERVICE_JOB_NOT_FOUND"

    # Ineligible job status (COMPLETED)
    resp_ineligible = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": str(seeded_env["job_tech1_completed"]),
            "items": [{"part_id": part_id, "requested_quantity": "1"}],
        },
    )
    assert resp_ineligible.status_code == 422
    assert resp_ineligible.json()["code"] == "JOB_NOT_ELIGIBLE_FOR_PART_REQUEST"

    # Reject forged client-supplied technician_id / request_status
    resp_forged = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": job_id,
            "requested_by_technician_id": str(seeded_env["tech2_id"]),
            "items": [{"part_id": part_id, "requested_quantity": "1"}],
        },
    )
    assert resp_forged.status_code == 422

    # Ensure ZERO incomplete headers or items persisted across all failed requests
    with sqlite_session_factory() as session:
        assert session.execute(select(func.count()).select_from(part_request)).scalar_one() == 0
        assert (
            session.execute(select(func.count()).select_from(part_request_item)).scalar_one() == 0
        )


def test_authorization_unauthenticated_roles_and_dual_role_technician(
    api_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    part_id = str(seeded_env["part_lnb"].part_id)  # type: ignore[attr-defined]
    job_id = str(seeded_env["job_tech1_active"])
    random_req_id = str(uuid.uuid4())
    payload = {"job_id": job_id, "items": [{"part_id": part_id, "requested_quantity": "1"}]}

    # Unauthenticated -> 401 on all 4 endpoints
    assert api_client.post("/api/v1/part-requests", json=payload).status_code == 401
    assert api_client.get("/api/v1/part-requests").status_code == 401
    assert api_client.get(f"/api/v1/part-requests/{random_req_id}").status_code == 401
    assert api_client.get(f"/api/v1/part-requests/{random_req_id}/status").status_code == 401

    # Front Desk and Manager-only -> 403 on all 4 endpoints
    for username in ("desk.user", "manager.user"):
        headers = _login_headers(api_client, username)
        assert (
            api_client.post("/api/v1/part-requests", headers=headers, json=payload).status_code
            == 403
        )
        assert api_client.get("/api/v1/part-requests", headers=headers).status_code == 403
        assert (
            api_client.get(f"/api/v1/part-requests/{random_req_id}", headers=headers).status_code
            == 403
        )
        assert (
            api_client.get(
                f"/api/v1/part-requests/{random_req_id}/status", headers=headers
            ).status_code
            == 403
        )

    # Dual-role MANAGER + TECHNICIAN with active technician profile & assigned job succeeds
    dual_headers = _login_headers(api_client, "dual.user")
    dual_resp = api_client.post(
        "/api/v1/part-requests",
        headers=dual_headers,
        json={
            "job_id": str(seeded_env["job_dual_active"]),
            "items": [{"part_id": part_id, "requested_quantity": "1"}],
        },
    )
    assert dual_resp.status_code == 201
    assert dual_resp.json()["requested_by_technician_id"] == str(seeded_env["dual_tech_id"])


def test_cross_technician_assignment_and_idor_retrieval_blocked(
    api_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    tech1_headers = _login_headers(api_client, "tech1.user")
    tech2_headers = _login_headers(api_client, "tech2.user")
    part_id = str(seeded_env["part_lnb"].part_id)  # type: ignore[attr-defined]

    # Tech1 cannot create a request for Tech2's job
    resp_unassigned = api_client.post(
        "/api/v1/part-requests",
        headers=tech1_headers,
        json={
            "job_id": str(seeded_env["job_tech2_active"]),
            "items": [{"part_id": part_id, "requested_quantity": "1"}],
        },
    )
    assert resp_unassigned.status_code == 403
    assert resp_unassigned.json()["code"] == "JOB_NOT_ASSIGNED_TO_TECHNICIAN"

    # Tech1 creates own request; Tech2 creates own request
    req1 = api_client.post(
        "/api/v1/part-requests",
        headers=tech1_headers,
        json={
            "job_id": str(seeded_env["job_tech1_active"]),
            "items": [{"part_id": part_id, "requested_quantity": "2"}],
        },
    )
    assert req1.status_code == 201
    req1_id = req1.json()["part_request_id"]

    req2 = api_client.post(
        "/api/v1/part-requests",
        headers=tech2_headers,
        json={
            "job_id": str(seeded_env["job_tech2_active"]),
            "items": [{"part_id": part_id, "requested_quantity": "3"}],
        },
    )
    assert req2.status_code == 201
    req2_id = req2.json()["part_request_id"]

    # Tech2 cannot see Tech1's request in list, even when filtering by Tech1's job_id
    tech2_list = api_client.get("/api/v1/part-requests", headers=tech2_headers)
    assert tech2_list.status_code == 200
    assert tech2_list.json()["total"] == 1
    assert [i["part_request_id"] for i in tech2_list.json()["items"]] == [req2_id]

    tech2_probe_job = api_client.get(
        f"/api/v1/part-requests?job_id={seeded_env['job_tech1_active']}",
        headers=tech2_headers,
    )
    assert tech2_probe_job.status_code == 200
    assert tech2_probe_job.json()["total"] == 0

    # Tech2 cannot fetch Tech1's detail or status (IDOR -> 404 zero-leakage)
    idor_detail = api_client.get(f"/api/v1/part-requests/{req1_id}", headers=tech2_headers)
    assert idor_detail.status_code == 404
    assert idor_detail.json()["code"] == "PART_REQUEST_NOT_FOUND"

    idor_status = api_client.get(f"/api/v1/part-requests/{req1_id}/status", headers=tech2_headers)
    assert idor_status.status_code == 404
    assert idor_status.json()["code"] == "PART_REQUEST_NOT_FOUND"


def test_list_detail_status_filters_and_pagination(
    api_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    headers = _login_headers(api_client, "tech1.user")
    part_lnb = str(seeded_env["part_lnb"].part_id)  # type: ignore[attr-defined]
    part_cable = str(seeded_env["part_cable"].part_id)  # type: ignore[attr-defined]
    job1 = str(seeded_env["job_tech1_active"])
    job2 = str(seeded_env["job_tech1_second"])

    r1 = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={"job_id": job1, "items": [{"part_id": part_lnb, "requested_quantity": "1.000"}]},
    )
    assert r1.status_code == 201
    r1_id = r1.json()["part_request_id"]

    r2 = api_client.post(
        "/api/v1/part-requests",
        headers=headers,
        json={
            "job_id": job2,
            "items": [
                {"part_id": part_lnb, "requested_quantity": "2.000"},
                {"part_id": part_cable, "requested_quantity": "10.000"},
            ],
        },
    )
    assert r2.status_code == 201
    r2_id = r2.json()["part_request_id"]

    # Pagination
    page1 = api_client.get("/api/v1/part-requests?page=1&page_size=1", headers=headers)
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["total"] == 2
    assert body1["page"] == 1
    assert body1["page_size"] == 1
    assert body1["total_pages"] == 2
    assert len(body1["items"]) == 1

    # Filter by job_id
    by_job = api_client.get(f"/api/v1/part-requests?job_id={job2}", headers=headers)
    assert by_job.status_code == 200
    assert by_job.json()["total"] == 1
    assert by_job.json()["items"][0]["part_request_id"] == r2_id
    assert len(by_job.json()["items"][0]["items"]) == 2

    # Filter by request_status
    by_pending = api_client.get("/api/v1/part-requests?request_status=PENDING", headers=headers)
    assert by_pending.status_code == 200
    assert by_pending.json()["total"] == 2

    by_approved = api_client.get("/api/v1/part-requests?request_status=APPROVED", headers=headers)
    assert by_approved.status_code == 200
    assert by_approved.json()["total"] == 0

    # Detail retrieval
    detail = api_client.get(f"/api/v1/part-requests/{r2_id}", headers=headers)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["part_request_id"] == r2_id
    assert detail_body["job_number"] == "JOB-2026-1002"
    assert detail_body["job_status"] == "ASSIGNED"
    assert detail_body["request_status"] == "PENDING"
    assert len(detail_body["items"]) == 2

    # Status retrieval
    status_resp = api_client.get(f"/api/v1/part-requests/{r1_id}/status", headers=headers)
    assert status_resp.status_code == 200
    status_body = status_resp.json()
    assert status_body["part_request_id"] == r1_id
    assert status_body["job_number"] == "JOB-2026-1001"
    assert status_body["request_status"] == "PENDING"
    assert status_body["item_count"] == 1
    assert len(status_body["item_statuses"]) == 1
    assert status_body["item_statuses"][0]["sku"] == "LNB-001"
    assert status_body["item_statuses"][0]["requested_quantity"] == "1.000"
    assert status_body["item_statuses"][0]["approved_quantity"] == "0.000"
    assert status_body["item_statuses"][0]["item_status"] == "PENDING"

    # Non-existent ID -> 404
    missing = api_client.get(f"/api/v1/part-requests/{uuid.uuid4()}", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["code"] == "PART_REQUEST_NOT_FOUND"


def test_technician_remains_blocked_from_stock_balances_and_adjustments(
    api_client: TestClient,
    seeded_env: dict[str, object],
) -> None:
    """Confirm M6-02 stock isolation remains intact alongside M6-03 part requests."""
    tech_headers = _login_headers(api_client, "tech1.user")
    assert api_client.get("/api/v1/stock-balances", headers=tech_headers).status_code == 403
    assert api_client.get("/api/v1/stock-locations", headers=tech_headers).status_code == 403
    assert (
        api_client.post(
            "/api/v1/stock-adjustments",
            headers=tech_headers,
            json={
                "part_id": str(seeded_env["part_lnb"].part_id),  # type: ignore[attr-defined]
                "stock_location_id": str(seeded_env["shop"].stock_location_id),  # type: ignore[attr-defined]
                "direction": "INCREASE",
                "quantity": "1.000",
                "reason": "Unauthorized technician attempt",
            },
        ).status_code
        == 403
    )


def test_openapi_exposes_part_request_endpoints(api_client: TestClient) -> None:
    spec = api_client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/api/v1/part-requests" in paths
    assert "post" in paths["/api/v1/part-requests"]
    assert "get" in paths["/api/v1/part-requests"]
    assert "/api/v1/part-requests/{part_request_id}" in paths
    assert "get" in paths["/api/v1/part-requests/{part_request_id}"]
    assert "/api/v1/part-requests/{part_request_id}/status" in paths
    assert "get" in paths["/api/v1/part-requests/{part_request_id}/status"]
