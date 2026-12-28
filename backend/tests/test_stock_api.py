"""End-to-end API tests for remediated M6-02 single-location stock management."""

import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select, update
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
from app.models.domain import stock_balance, stock_location, stock_movement
from app.repositories.sqlalchemy_security import (
    SqlAlchemyAuditLogRepository,
    SqlAlchemyRoleRepository,
    SqlAlchemyStaffUserRepository,
)
from app.repositories.stock import SqlAlchemyStockBalanceRepository
from tests.conftest import TEST_JWT_SECRET, TEST_STAFF_PASSWORD


@pytest.fixture()
def sqlite_session_factory() -> Iterator[sessionmaker[Session]]:
    """Create an isolated SQLite database with foreign keys enabled for full API tests."""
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
        dbapi_connection.create_function(
            "gen_random_uuid",
            0,
            lambda: uuid.uuid4().hex,
        )

    Base.metadata.create_all(engine)
    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    try:
        yield factory
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def seeded_env(sqlite_session_factory: sessionmaker[Session]) -> dict[str, object]:
    """Seed roles and internal staff accounts (Manager, Technician, Front Desk)."""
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
        tech_user = user_repo.create(
            full_name="Kasun Silva",
            email="tech@silverline.example.com",
            username="tech.user",
            password_hash=pw_hash,
            phone="+94770000002",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        front_desk = user_repo.create(
            full_name="Nimali Fernando",
            email="desk@silverline.example.com",
            username="desk.user",
            password_hash=pw_hash,
            phone="+94770000003",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )

    return {
        "manager": manager,
        "tech_user": tech_user,
        "front_desk": front_desk,
    }


@pytest.fixture()
def stock_client(
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> Iterator[TestClient]:
    """Provide a TestClient wired to the real SQLAlchemy repositories over SQLite."""
    settings = Settings(
        _env_file=None,
        app_name="Silverline ServiceFlow API (Stock Tests)",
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

    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def _auth_header(client: TestClient, username: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": TEST_STAFF_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_part(
    client: TestClient,
    headers: dict[str, str],
    *,
    sku: str = "LCD-001",
    part_name: str = "OLED Screen Assembly",
    unit_of_measure: str = "EACH",
    reorder_level: str = "5.000",
) -> dict:
    resp = client.post(
        "/api/v1/parts",
        headers=headers,
        json={
            "sku": sku,
            "part_name": part_name,
            "unit_of_measure": unit_of_measure,
            "reorder_level": reorder_level,
        },
    )
    assert resp.status_code == 201
    return resp.json()


def _create_shop_location(
    client: TestClient,
    headers: dict[str, str],
    *,
    name: str = "Main Shop Store",
) -> dict:
    resp = client.post(
        "/api/v1/stock-locations",
        headers=headers,
        json={"location_name": name, "location_type": "SHOP"},
    )
    assert resp.status_code == 201
    return resp.json()


# ---------------------------------------------------------------------------
# 1. Single common SHOP stock location behavior
# ---------------------------------------------------------------------------
def test_single_common_shop_location_lifecycle(
    stock_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")

    # Before creation, /common returns 404
    assert (
        stock_client.get("/api/v1/stock-locations/common", headers=mgr_headers).status_code == 404
    )

    # Create single common SHOP location (location_type defaults to SHOP)
    create_resp = stock_client.post(
        "/api/v1/stock-locations",
        headers=mgr_headers,
        json={"location_name": "  Main Shop Store  "},
    )
    assert create_resp.status_code == 201
    shop = create_resp.json()
    assert shop["location_name"] == "Main Shop Store"
    assert shop["location_type"] == "SHOP"
    assert shop["is_active"] is True
    assert "technician_id" not in shop

    # Second stock location creation must fail with 409 SHOP_LOCATION_ALREADY_EXISTS
    second_resp = stock_client.post(
        "/api/v1/stock-locations",
        headers=mgr_headers,
        json={"location_name": "Second Branch", "location_type": "SHOP"},
    )
    assert second_resp.status_code == 409
    assert second_resp.json()["code"] == "SHOP_LOCATION_ALREADY_EXISTS"

    # Retrieve via /common, /{id}, and list
    common_resp = stock_client.get("/api/v1/stock-locations/common", headers=mgr_headers)
    assert common_resp.status_code == 200
    assert common_resp.json()["stock_location_id"] == shop["stock_location_id"]

    detail_resp = stock_client.get(
        f"/api/v1/stock-locations/{shop['stock_location_id']}",
        headers=mgr_headers,
    )
    assert detail_resp.status_code == 200
    assert detail_resp.json()["location_name"] == "Main Shop Store"

    list_resp = stock_client.get("/api/v1/stock-locations?search=Main", headers=mgr_headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert list_resp.json()["items"][0]["stock_location_id"] == shop["stock_location_id"]

    # Filter stock locations by is_active=true and is_active=false
    active_list = stock_client.get("/api/v1/stock-locations?is_active=true", headers=mgr_headers)
    assert active_list.status_code == 200
    assert active_list.json()["total"] == 1
    assert active_list.json()["items"][0]["is_active"] is True

    inactive_list = stock_client.get(
        "/api/v1/stock-locations?is_active=false",
        headers=mgr_headers,
    )
    assert inactive_list.status_code == 200
    assert inactive_list.json()["total"] == 0
    assert inactive_list.json()["items"] == []

    # No-op PATCH writes zero additional audit entries
    noop_resp = stock_client.patch(
        f"/api/v1/stock-locations/{shop['stock_location_id']}",
        headers=mgr_headers,
        json={"location_name": "Main Shop Store"},
    )
    assert noop_resp.status_code == 200
    with sqlite_session_factory() as session:
        audits = SqlAlchemyAuditLogRepository(session).list_entries(entity_type="stock_location")
        assert len(audits) == 1

    # Rename writes exactly one update audit entry
    patch_resp = stock_client.patch(
        f"/api/v1/stock-locations/{shop['stock_location_id']}",
        headers=mgr_headers,
        json={"location_name": "Silverline Common Store"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["location_name"] == "Silverline Common Store"
    with sqlite_session_factory() as session:
        audits = SqlAlchemyAuditLogRepository(session).list_entries(entity_type="stock_location")
        assert len(audits) == 2

    # Missing location ID returns 404 on GET and PATCH
    missing_id = str(uuid.uuid4())
    assert (
        stock_client.get(f"/api/v1/stock-locations/{missing_id}", headers=mgr_headers).status_code
        == 404
    )
    assert (
        stock_client.patch(
            f"/api/v1/stock-locations/{missing_id}",
            headers=mgr_headers,
            json={"location_name": "Ghost"},
        ).status_code
        == 404
    )


@pytest.mark.parametrize(
    "payload",
    [
        # TECHNICIAN_CUSTODY is no longer supported
        {
            "location_name": "Tech Custody",
            "location_type": "TECHNICIAN_CUSTODY",
        },
        # technician_id is forbidden
        {
            "location_name": "Main Shop",
            "location_type": "SHOP",
            "technician_id": str(uuid.uuid4()),
        },
        # Unsupported type
        {
            "location_name": "Damaged Bin",
            "location_type": "DAMAGED_HOLD",
        },
        # Whitespace / too-short location_name
        {"location_name": "   "},
        {"location_name": "A"},
        # Control character in name
        {"location_name": "Main\nShop"},
        # Extra unexpected field
        {"location_name": "Main Shop", "unexpected": True},
    ],
)
def test_invalid_location_payloads_rejected(
    stock_client: TestClient,
    payload: dict,
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    resp = stock_client.post("/api/v1/stock-locations", headers=mgr_headers, json=payload)
    assert resp.status_code == 422


def test_invalid_location_patch_and_deactivation_always_rejected(
    stock_client: TestClient,
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    part = _create_part(stock_client, mgr_headers, sku="DEACT-API-01", part_name="Display Ribbon")
    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")
    shop_id = shop["stock_location_id"]

    # Empty PATCH, null field, and immutable field rejected
    assert (
        stock_client.patch(
            f"/api/v1/stock-locations/{shop_id}", headers=mgr_headers, json={}
        ).status_code
        == 422
    )
    assert (
        stock_client.patch(
            f"/api/v1/stock-locations/{shop_id}",
            headers=mgr_headers,
            json={"location_name": None},
        ).status_code
        == 422
    )
    assert (
        stock_client.patch(
            f"/api/v1/stock-locations/{shop_id}",
            headers=mgr_headers,
            json={"location_type": "SHOP"},
        ).status_code
        == 422
    )

    # Deactivation must be rejected when stock balance is zero (before opening stock)
    deact_zero = stock_client.patch(
        f"/api/v1/stock-locations/{shop_id}",
        headers=mgr_headers,
        json={"is_active": False},
    )
    assert deact_zero.status_code == 422
    assert deact_zero.json()["code"] == "COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED"

    # Record positive opening stock; deactivation must still be rejected
    assert (
        stock_client.post(
            "/api/v1/stock-balances/opening-stock",
            headers=mgr_headers,
            json={
                "part_id": part["part_id"],
                "stock_location_id": shop_id,
                "quantity": "4.000",
                "reason": "Opening count",
            },
        ).status_code
        == 201
    )
    deact_positive = stock_client.patch(
        f"/api/v1/stock-locations/{shop_id}",
        headers=mgr_headers,
        json={"is_active": False},
    )
    assert deact_positive.status_code == 422
    assert deact_positive.json()["code"] == "COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED"

    # Drain balance back to 0.000; deactivation must STILL be rejected (even alongside rename)
    assert (
        stock_client.post(
            "/api/v1/stock-adjustments",
            headers=mgr_headers,
            json={
                "part_id": part["part_id"],
                "stock_location_id": shop_id,
                "direction": "DECREASE",
                "quantity": "4.000",
                "reason": "Drain balance to zero",
            },
        ).status_code
        == 201
    )
    deact_drained = stock_client.patch(
        f"/api/v1/stock-locations/{shop_id}",
        headers=mgr_headers,
        json={"location_name": "Should Not Apply", "is_active": False},
    )
    assert deact_drained.status_code == 422
    assert deact_drained.json()["code"] == "COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED"

    # Common location remains active and normal non-deactivating updates still work
    normal_update = stock_client.patch(
        f"/api/v1/stock-locations/{shop_id}",
        headers=mgr_headers,
        json={"location_name": "Active Main Shop", "is_active": True},
    )
    assert normal_update.status_code == 200
    assert normal_update.json()["location_name"] == "Active Main Shop"
    assert normal_update.json()["is_active"] is True


# ---------------------------------------------------------------------------
# 2. Strict Manager-only authorization (Technicians & Front Desk denied ALL)
# ---------------------------------------------------------------------------
def test_technicians_and_front_desk_cannot_read_or_modify_stock(
    stock_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    tech_headers = _auth_header(stock_client, "tech.user")
    desk_headers = _auth_header(stock_client, "desk.user")

    part = _create_part(stock_client, mgr_headers, sku="AUTH-001", part_name="Connector Jack")
    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")
    part_id = part["part_id"]
    shop_id = shop["stock_location_id"]

    # Unauthenticated calls fail with 401
    assert stock_client.get("/api/v1/stock-locations").status_code == 401
    assert stock_client.get("/api/v1/stock-locations/common").status_code == 401
    assert stock_client.get("/api/v1/stock-balances").status_code == 401
    assert (
        stock_client.get(f"/api/v1/stock-balances/parts/{part_id}/locations/{shop_id}").status_code
        == 401
    )
    assert (
        stock_client.post(
            "/api/v1/stock-balances/opening-stock",
            json={
                "part_id": part_id,
                "stock_location_id": shop_id,
                "quantity": "5.000",
                "reason": "Unauth attempt",
            },
        ).status_code
        == 401
    )

    # Both Technician and Front Desk are rejected (403) on EVERY read & write endpoint
    for non_mgr_headers in (tech_headers, desk_headers):
        assert (
            stock_client.get("/api/v1/stock-locations", headers=non_mgr_headers).status_code == 403
        )
        assert (
            stock_client.get("/api/v1/stock-locations/common", headers=non_mgr_headers).status_code
            == 403
        )
        assert (
            stock_client.get(
                f"/api/v1/stock-locations/{shop_id}", headers=non_mgr_headers
            ).status_code
            == 403
        )
        assert (
            stock_client.post(
                "/api/v1/stock-locations",
                headers=non_mgr_headers,
                json={"location_name": "Unauthorized Store"},
            ).status_code
            == 403
        )
        assert (
            stock_client.patch(
                f"/api/v1/stock-locations/{shop_id}",
                headers=non_mgr_headers,
                json={"location_name": "Renamed Unauth"},
            ).status_code
            == 403
        )
        # Authorization precedence: unauthorized deactivation returns 403, never 422.
        unauth_deact = stock_client.patch(
            f"/api/v1/stock-locations/{shop_id}",
            headers=non_mgr_headers,
            json={"is_active": False},
        )
        assert unauth_deact.status_code == 403
        assert unauth_deact.json()["code"] == "INSUFFICIENT_PERMISSIONS"
        assert (
            stock_client.get("/api/v1/stock-balances", headers=non_mgr_headers).status_code == 403
        )
        assert (
            stock_client.get(
                f"/api/v1/stock-balances/parts/{part_id}/locations/{shop_id}",
                headers=non_mgr_headers,
            ).status_code
            == 403
        )
        assert (
            stock_client.post(
                "/api/v1/stock-balances/opening-stock",
                headers=non_mgr_headers,
                json={
                    "part_id": part_id,
                    "stock_location_id": shop_id,
                    "quantity": "5.000",
                    "reason": "Unauthorized opening stock",
                },
            ).status_code
            == 403
        )
        assert (
            stock_client.post(
                "/api/v1/stock-adjustments",
                headers=non_mgr_headers,
                json={
                    "part_id": part_id,
                    "stock_location_id": shop_id,
                    "direction": "INCREASE",
                    "quantity": "5.000",
                    "reason": "Unauthorized adjustment",
                },
            ).status_code
            == 403
        )
        assert (
            stock_client.get("/api/v1/stock-adjustments", headers=non_mgr_headers).status_code
            == 403
        )

    # Confirm zero balance or movement side effects from denied calls
    with sqlite_session_factory() as session:
        assert session.execute(select(func.count()).select_from(stock_balance)).scalar_one() == 0
        assert session.execute(select(func.count()).select_from(stock_movement)).scalar_one() == 0

    # Deactivated manager token is immediately rejected with 401 ACCOUNT_INACTIVE
    with sqlite_session_factory() as session:
        user_repo = SqlAlchemyStaffUserRepository(session)
        mgr = user_repo.get_by_username("manager.user")
        assert mgr is not None
        user_repo.set_active_status(mgr.user_id, False)

    inactive_resp = stock_client.get("/api/v1/stock-balances", headers=mgr_headers)
    assert inactive_resp.status_code == 401
    assert inactive_resp.json()["code"] == "ACCOUNT_INACTIVE"


# ---------------------------------------------------------------------------
# 3. Opening stock required before adjustments + full adjustment & consistency workflow
# ---------------------------------------------------------------------------
def test_opening_stock_required_before_adjustment_and_full_consistency(
    stock_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
    seeded_env: dict[str, object],
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    part = _create_part(stock_client, mgr_headers, sku="BAT-500", part_name="Li-Ion Battery")
    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")
    part_id = part["part_id"]
    shop_id = shop["stock_location_id"]

    # Lookup before opening stock returns 0.000 and has_balance_record=False
    initial = stock_client.get(
        f"/api/v1/stock-balances/parts/{part_id}/locations/{shop_id}",
        headers=mgr_headers,
    )
    assert initial.status_code == 200
    assert Decimal(initial.json()["quantity_on_hand"]) == Decimal("0.000")
    assert initial.json()["has_balance_record"] is False
    assert initial.json()["sku"] == "BAT-500"

    # Adjustment (INCREASE/DECREASE) before opening stock must fail with 422 OPENING_STOCK_REQUIRED
    for direction in ("INCREASE", "DECREASE"):
        no_open = stock_client.post(
            "/api/v1/stock-adjustments",
            headers=mgr_headers,
            json={
                "part_id": part_id,
                "stock_location_id": shop_id,
                "direction": direction,
                "quantity": "3.000",
                "reason": "Premature adjustment before opening stock",
            },
        )
        assert no_open.status_code == 422
        assert no_open.json()["code"] == "OPENING_STOCK_REQUIRED"

    # Verify no balance row was auto-created
    with sqlite_session_factory() as session:
        assert session.execute(select(func.count()).select_from(stock_balance)).scalar_one() == 0

    # Opening stock entry succeeds
    opening = stock_client.post(
        "/api/v1/stock-balances/opening-stock",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "quantity": "20.500",
            "reason": "Opening physical inventory audit",
        },
    )
    assert opening.status_code == 201
    open_body = opening.json()
    assert Decimal(open_body["previous_quantity"]) == Decimal("0.000")
    assert Decimal(open_body["new_quantity"]) == Decimal("20.500")
    assert Decimal(open_body["balance"]["quantity_on_hand"]) == Decimal("20.500")
    assert open_body["balance"]["has_balance_record"] is True
    assert open_body["movement"]["movement_type"] == "RECEIPT"
    assert open_body["movement"]["from_location_id"] is None
    assert open_body["movement"]["to_location_id"] == shop_id
    assert open_body["movement"]["performed_by_user_id"] == str(seeded_env["manager"].user_id)
    assert (
        open_body["movement"]["reference_note"] == "OPENING_STOCK: Opening physical inventory audit"
    )

    # Duplicate opening stock returns 409 DUPLICATE_OPENING_STOCK
    dup_opening = stock_client.post(
        "/api/v1/stock-balances/opening-stock",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "quantity": "5.000",
            "reason": "Accidental duplicate entry",
        },
    )
    assert dup_opening.status_code == 409
    assert dup_opening.json()["code"] == "DUPLICATE_OPENING_STOCK"

    # Adjustments: +4.250 then -9.750 => 15.000
    inc = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "INCREASE",
            "quantity": "4.250",
            "reason": "Found extra box during stock count",
            "reference_code": "CNT-2026-01",
        },
    )
    assert inc.status_code == 201
    assert Decimal(inc.json()["previous_quantity"]) == Decimal("20.500")
    assert Decimal(inc.json()["new_quantity"]) == Decimal("24.750")
    assert Decimal(inc.json()["balance"]["quantity_on_hand"]) == Decimal("24.750")

    # Duplicate reference_code rejected with 409 DUPLICATE_STOCK_ADJUSTMENT
    dup_adj = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "INCREASE",
            "quantity": "4.250",
            "reason": "Retry of same adjustment",
            "reference_code": "cnt-2026-01",
        },
    )
    assert dup_adj.status_code == 409
    assert dup_adj.json()["code"] == "DUPLICATE_STOCK_ADJUSTMENT"

    dec = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "DECREASE",
            "quantity": "9.750",
            "reason": "Damaged units written off after manager inspection",
            "reference_code": "WOF-2026-01",
        },
    )
    assert dec.status_code == 201
    assert Decimal(dec.json()["previous_quantity"]) == Decimal("24.750")
    assert Decimal(dec.json()["new_quantity"]) == Decimal("15.000")
    assert dec.json()["movement"]["from_location_id"] == shop_id
    assert dec.json()["movement"]["to_location_id"] is None

    # List balances by part_id, stock_location_id, and non_zero_only + pagination
    list_balances = stock_client.get(
        f"/api/v1/stock-balances?part_id={part_id}&stock_location_id={shop_id}"
        "&non_zero_only=true&page=1&page_size=1",
        headers=mgr_headers,
    )
    assert list_balances.status_code == 200
    assert list_balances.json()["total"] == 1
    assert list_balances.json()["total_pages"] == 1

    other_loc_balances = stock_client.get(
        f"/api/v1/stock-balances?stock_location_id={uuid.uuid4()}",
        headers=mgr_headers,
    )
    assert other_loc_balances.status_code == 200
    assert other_loc_balances.json()["total"] == 0
    assert other_loc_balances.json()["items"] == []

    receipts = stock_client.get(
        f"/api/v1/stock-adjustments?part_id={part_id}&movement_type=RECEIPT",
        headers=mgr_headers,
    )
    assert receipts.status_code == 200
    assert receipts.json()["total"] == 1

    adjustments = stock_client.get(
        f"/api/v1/stock-adjustments?part_id={part_id}&movement_type=ADJUSTMENT&page=2&page_size=1",
        headers=mgr_headers,
    )
    assert adjustments.status_code == 200
    assert adjustments.json()["total"] == 2
    assert adjustments.json()["total_pages"] == 2
    assert len(adjustments.json()["items"]) == 1

    # Verify ledger reconciliation & audit log entries directly in DB
    with sqlite_session_factory() as session:
        repo = SqlAlchemyStockBalanceRepository(session)
        assert repo.calculate_ledger_net_quantity(
            uuid.UUID(part_id), uuid.UUID(shop_id)
        ) == Decimal("15.000")
        audit_entries = SqlAlchemyAuditLogRepository(session).list_entries(
            entity_type="stock_movement"
        )
        assert len(audit_entries) == 3
        assert {e.action_type for e in audit_entries} == {
            "OPENING_STOCK_RECORDED",
            "STOCK_ADJUSTED",
        }


@contextmanager
def _file_sqlite_test_client(
    db_file: Path,
) -> Iterator[tuple[TestClient, sessionmaker[Session]]]:
    """Build an isolated file-backed WAL SQLite TestClient safe for multi-threaded tests."""
    engine = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 15},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _configure_file_sqlite(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()
        dbapi_connection.create_function(
            "gen_random_uuid",
            0,
            lambda: uuid.uuid4().hex,
        )

    Base.metadata.create_all(engine)
    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    try:
        with factory() as seed_session:
            role_repo = SqlAlchemyRoleRepository(seed_session)
            for role_def in STANDARD_ROLE_DEFINITIONS:
                role_repo.ensure_role(role_def.role_name, role_def.description)
            user_repo = SqlAlchemyStaffUserRepository(seed_session)
            user_repo.create(
                full_name="Amal Perera",
                email="manager@silverline.example.com",
                username="manager.user",
                password_hash=hash_password(TEST_STAFF_PASSWORD),
                phone="+94770000001",
                roles=[StaffRole.MANAGER],
                is_active=True,
            )

        settings = Settings(
            _env_file=None,
            app_name="Silverline ServiceFlow API (Concurrency Test)",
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
            with factory() as session:
                yield session

        app = create_application(settings=settings)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_db_session] = _override_db
        app.dependency_overrides[get_token_revocation_store_dep] = lambda: revocation_store
        app.dependency_overrides[get_login_rate_limiter_dep] = lambda: rate_limiter
        app.dependency_overrides[get_failed_login_tracker_dep] = lambda: failed_tracker

        with TestClient(app) as client:
            yield client, factory
    finally:
        engine.dispose()


def test_concurrent_shop_location_creation(tmp_path: Path) -> None:
    """Two concurrent requests to create the common SHOP location must yield 201 + 409."""
    with _file_sqlite_test_client(tmp_path / "concurrent_shop.db") as (client, factory):
        mgr_headers = _auth_header(client, "manager.user")

        def _create_shop(idx: int) -> tuple[int, str | None]:
            resp = client.post(
                "/api/v1/stock-locations",
                headers=mgr_headers,
                json={"location_name": f"Main Shop {idx}"},
            )
            body = resp.json()
            return resp.status_code, body.get("code")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(_create_shop, range(2)), key=lambda item: item[0])

        assert results[0][0] == 201
        assert results[1] == (409, "SHOP_LOCATION_ALREADY_EXISTS")

        with factory() as verify_session:
            count = verify_session.execute(
                select(func.count()).select_from(stock_location)
            ).scalar_one()
            assert count == 1


def test_concurrent_opening_stock_for_same_part_and_location(tmp_path: Path) -> None:
    """Two concurrent opening-stock requests for the same part/location must yield 201 + 409."""
    with _file_sqlite_test_client(tmp_path / "concurrent_opening.db") as (client, factory):
        mgr_headers = _auth_header(client, "manager.user")
        part = _create_part(client, mgr_headers, sku="OPEN-CONC-01", part_name="OLED Flex")
        shop = _create_shop_location(client, mgr_headers, name="Main Shop")
        part_id = part["part_id"]
        shop_id = shop["stock_location_id"]

        def _submit_opening(_idx: int) -> tuple[int, str | None]:
            resp = client.post(
                "/api/v1/stock-balances/opening-stock",
                headers=mgr_headers,
                json={
                    "part_id": part_id,
                    "stock_location_id": shop_id,
                    "quantity": "15.000",
                    "reason": "Concurrent opening stock entry",
                },
            )
            body = resp.json()
            return resp.status_code, body.get("code")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(_submit_opening, range(2)), key=lambda item: item[0])

        assert results[0][0] == 201
        assert results[1] == (409, "DUPLICATE_OPENING_STOCK")

        with factory() as verify_session:
            bal_count = verify_session.execute(
                select(func.count()).select_from(stock_balance)
            ).scalar_one()
            mov_count = verify_session.execute(
                select(func.count()).select_from(stock_movement)
            ).scalar_one()
            repo = SqlAlchemyStockBalanceRepository(verify_session)
            net = repo.calculate_ledger_net_quantity(uuid.UUID(part_id), uuid.UUID(shop_id))
            bal = repo.get_balance(uuid.UUID(part_id), uuid.UUID(shop_id))
            assert bal_count == 1
            assert mov_count == 1
            assert bal is not None
            assert bal.quantity_on_hand == net == Decimal("15.000")


def test_concurrent_duplicate_reference_code_and_decrease_contention(
    tmp_path: Path,
) -> None:
    """Verify concurrent duplicate reference_code retries never double-apply adjustments."""
    with _file_sqlite_test_client(tmp_path / "concurrent_stock.db") as (client, factory):
        mgr_headers = _auth_header(client, "manager.user")
        part = _create_part(client, mgr_headers, sku="CONC-001", part_name="RF Module")
        shop = _create_shop_location(client, mgr_headers, name="Main Shop")
        part_id = part["part_id"]
        shop_id = shop["stock_location_id"]

        assert (
            client.post(
                "/api/v1/stock-balances/opening-stock",
                headers=mgr_headers,
                json={
                    "part_id": part_id,
                    "stock_location_id": shop_id,
                    "quantity": "10.000",
                    "reason": "Opening stock for concurrency test",
                },
            ).status_code
            == 201
        )

        def _submit_same_ref(_idx: int) -> tuple[int, str | None]:
            resp = client.post(
                "/api/v1/stock-adjustments",
                headers=mgr_headers,
                json={
                    "part_id": part_id,
                    "stock_location_id": shop_id,
                    "direction": "DECREASE",
                    "quantity": "6.000",
                    "reason": "Concurrent duplicate retry test",
                    "reference_code": "CONC-REF-001",
                },
            )
            body = resp.json()
            return resp.status_code, body.get("code")

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = sorted(pool.map(_submit_same_ref, range(2)), key=lambda item: item[0])

        # Exactly one request succeeds (201); the duplicate fails cleanly with 409 or 422.
        assert results[0][0] == 201
        assert results[1][0] in {409, 422}
        assert results[1][1] in {
            "DUPLICATE_STOCK_ADJUSTMENT",
            "STOCK_BALANCE_CONFLICT",
            "INSUFFICIENT_STOCK",
        }

        lookup = client.get(
            f"/api/v1/stock-balances/parts/{part_id}/locations/{shop_id}",
            headers=mgr_headers,
        )
        assert lookup.status_code == 200
        assert Decimal(lookup.json()["quantity_on_hand"]) == Decimal("4.000")

        with factory() as verify_session:
            repo = SqlAlchemyStockBalanceRepository(verify_session)
            assert repo.calculate_ledger_net_quantity(
                uuid.UUID(part_id), uuid.UUID(shop_id)
            ) == Decimal("4.000")
            mov_count = verify_session.execute(
                select(func.count()).select_from(stock_movement)
            ).scalar_one()
            assert mov_count == 2


def test_nonexistent_part_and_location_handling(
    stock_client: TestClient,
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    part = _create_part(stock_client, mgr_headers, sku="REF-001", part_name="Router Antenna")
    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")
    missing_id = str(uuid.uuid4())

    r_part = stock_client.get(
        f"/api/v1/stock-balances/parts/{missing_id}/locations/{shop['stock_location_id']}",
        headers=mgr_headers,
    )
    assert r_part.status_code == 404
    assert r_part.json()["code"] == "PART_NOT_FOUND"

    r_loc = stock_client.get(
        f"/api/v1/stock-balances/parts/{part['part_id']}/locations/{missing_id}",
        headers=mgr_headers,
    )
    assert r_loc.status_code == 404
    assert r_loc.json()["code"] == "STOCK_LOCATION_NOT_FOUND"

    open_missing_part = stock_client.post(
        "/api/v1/stock-balances/opening-stock",
        headers=mgr_headers,
        json={
            "part_id": missing_id,
            "stock_location_id": shop["stock_location_id"],
            "quantity": "5.000",
            "reason": "Opening count",
        },
    )
    assert open_missing_part.status_code == 404
    assert open_missing_part.json()["code"] == "PART_NOT_FOUND"

    open_missing_loc = stock_client.post(
        "/api/v1/stock-balances/opening-stock",
        headers=mgr_headers,
        json={
            "part_id": part["part_id"],
            "stock_location_id": missing_id,
            "quantity": "5.000",
            "reason": "Opening count",
        },
    )
    assert open_missing_loc.status_code == 404
    assert open_missing_loc.json()["code"] == "STOCK_LOCATION_NOT_FOUND"

    adj_missing_part = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": missing_id,
            "stock_location_id": shop["stock_location_id"],
            "direction": "INCREASE",
            "quantity": "2.000",
            "reason": "Cycle count correction",
        },
    )
    assert adj_missing_part.status_code == 404
    assert adj_missing_part.json()["code"] == "PART_NOT_FOUND"

    adj_missing_loc = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": part["part_id"],
            "stock_location_id": missing_id,
            "direction": "INCREASE",
            "quantity": "2.000",
            "reason": "Cycle count correction",
        },
    )
    assert adj_missing_loc.status_code == 404
    assert adj_missing_loc.json()["code"] == "STOCK_LOCATION_NOT_FOUND"


# ---------------------------------------------------------------------------
# 4. Validation, [REF:] forging prevention, insufficient stock, inactive entities
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad_qty", ["0", "0.000", "-1", "-0.001", "1.2345", "not-a-number"])
def test_zero_negative_and_malformed_quantities_rejected(
    stock_client: TestClient,
    bad_qty: str,
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    part = _create_part(stock_client, mgr_headers, sku="QTY-001", part_name="Charging Port")
    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")

    assert (
        stock_client.post(
            "/api/v1/stock-balances/opening-stock",
            headers=mgr_headers,
            json={
                "part_id": part["part_id"],
                "stock_location_id": shop["stock_location_id"],
                "quantity": bad_qty,
                "reason": "Testing invalid quantity",
            },
        ).status_code
        == 422
    )
    assert (
        stock_client.post(
            "/api/v1/stock-adjustments",
            headers=mgr_headers,
            json={
                "part_id": part["part_id"],
                "stock_location_id": shop["stock_location_id"],
                "direction": "INCREASE",
                "quantity": bad_qty,
                "reason": "Testing invalid quantity",
            },
        ).status_code
        == 422
    )


def test_invalid_adjustments_ref_forging_and_inactive_entities(
    stock_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    part = _create_part(stock_client, mgr_headers, sku="ADJ-001", part_name="Speaker Module")
    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")
    part_id = part["part_id"]
    shop_id = shop["stock_location_id"]

    assert (
        stock_client.post(
            "/api/v1/stock-balances/opening-stock",
            headers=mgr_headers,
            json={
                "part_id": part_id,
                "stock_location_id": shop_id,
                "quantity": "5.000",
                "reason": "Opening stock count",
            },
        ).status_code
        == 201
    )

    # Decrease exceeding balance -> 422 INSUFFICIENT_STOCK
    over_dec = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "DECREASE",
            "quantity": "5.001",
            "reason": "Excessive write-off",
        },
    )
    assert over_dec.status_code == 422
    assert over_dec.json()["code"] == "INSUFFICIENT_STOCK"

    # Invalid direction, short reason, forged [REF:...] reason, bracketed reference_code -> 422
    for invalid_payload in (
        {
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "SET",
            "quantity": "1.000",
            "reason": "Invalid direction",
        },
        {
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "INCREASE",
            "quantity": "1.000",
            "reason": "no",
        },
        {
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "INCREASE",
            "quantity": "1.000",
            "reason": "[REF:FAKE-01] Forged reference prefix",
        },
        {
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "INCREASE",
            "quantity": "1.000",
            "reason": "Bracket ref check",
            "reference_code": "BAD[REF]",
        },
    ):
        resp = stock_client.post(
            "/api/v1/stock-adjustments",
            headers=mgr_headers,
            json=invalid_payload,
        )
        assert resp.status_code == 422

    # Inactive part blocks opening stock & INCREASE, but allows Manager DECREASE write-off
    assert (
        stock_client.patch(
            f"/api/v1/parts/{part_id}",
            headers=mgr_headers,
            json={"is_active": False},
        ).status_code
        == 200
    )
    inc_inactive_part = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "INCREASE",
            "quantity": "1.000",
            "reason": "Cannot increase inactive part",
        },
    )
    assert inc_inactive_part.status_code == 422
    assert inc_inactive_part.json()["code"] == "PART_INACTIVE"

    dec_inactive_part = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": part_id,
            "stock_location_id": shop_id,
            "direction": "DECREASE",
            "quantity": "5.000",
            "reason": "Write off obsolete inactive part stock",
        },
    )
    assert dec_inactive_part.status_code == 201
    assert Decimal(dec_inactive_part.json()["new_quantity"]) == Decimal("0.000")

    # Defensive guard: if a shop row is ever inactive in DB, opening stock & adjustments fail
    with sqlite_session_factory() as session:
        session.execute(
            update(stock_location)
            .where(stock_location.c.stock_location_id == uuid.UUID(shop_id))
            .values(is_active=False)
        )
        session.commit()

    active_part2 = _create_part(stock_client, mgr_headers, sku="ADJ-002", part_name="Mic Module")
    open_inactive_loc = stock_client.post(
        "/api/v1/stock-balances/opening-stock",
        headers=mgr_headers,
        json={
            "part_id": active_part2["part_id"],
            "stock_location_id": shop_id,
            "quantity": "1.000",
            "reason": "Opening at inactive shop",
        },
    )
    assert open_inactive_loc.status_code == 422
    assert open_inactive_loc.json()["code"] == "STOCK_LOCATION_INACTIVE"

    adj_inactive_loc = stock_client.post(
        "/api/v1/stock-adjustments",
        headers=mgr_headers,
        json={
            "part_id": active_part2["part_id"],
            "stock_location_id": shop_id,
            "direction": "INCREASE",
            "quantity": "1.000",
            "reason": "Adjustment at inactive shop",
        },
    )
    assert adj_inactive_loc.status_code == 422
    assert adj_inactive_loc.json()["code"] == "STOCK_LOCATION_INACTIVE"

    # Invalid movement_type filter on history -> 422
    bad_filter = stock_client.get(
        "/api/v1/stock-adjustments?movement_type=ISSUE",
        headers=mgr_headers,
    )
    assert bad_filter.status_code == 422
    assert bad_filter.json()["code"] == "INVALID_MOVEMENT_TYPE_FILTER"

    # Pagination boundary validation -> 422
    assert stock_client.get("/api/v1/stock-balances?page=0", headers=mgr_headers).status_code == 422
    assert (
        stock_client.get("/api/v1/stock-balances?page_size=101", headers=mgr_headers).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# 5. API-level atomic rollback check (balance + movement + audit)
# ---------------------------------------------------------------------------
def test_api_adjustment_rolls_back_atomically_on_internal_error(
    stock_client: TestClient,
    sqlite_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")
    part = _create_part(stock_client, mgr_headers, sku="RB-001", part_name="Fiber Patch Cord")
    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")

    assert (
        stock_client.post(
            "/api/v1/stock-balances/opening-stock",
            headers=mgr_headers,
            json={
                "part_id": part["part_id"],
                "stock_location_id": shop["stock_location_id"],
                "quantity": "12.000",
                "reason": "Opening balance before rollback test",
            },
        ).status_code
        == 201
    )

    def _fail_movement(self, **_kwargs: object) -> None:
        raise RuntimeError("Simulated DB crash after balance write")

    monkeypatch.setattr(SqlAlchemyStockBalanceRepository, "_insert_movement_row", _fail_movement)

    with TestClient(stock_client.app, raise_server_exceptions=False) as safe_client:
        err_resp = safe_client.post(
            "/api/v1/stock-adjustments",
            headers=mgr_headers,
            json={
                "part_id": part["part_id"],
                "stock_location_id": shop["stock_location_id"],
                "direction": "DECREASE",
                "quantity": "5.000",
                "reason": "Should fully roll back",
            },
        )
    assert err_resp.status_code == 500
    assert err_resp.json()["code"] == "INTERNAL_SERVER_ERROR"

    lookup = stock_client.get(
        f"/api/v1/stock-balances/parts/{part['part_id']}/locations/{shop['stock_location_id']}",
        headers=mgr_headers,
    )
    assert lookup.status_code == 200
    assert Decimal(lookup.json()["quantity_on_hand"]) == Decimal("12.000")

    with sqlite_session_factory() as session:
        assert session.execute(select(func.count()).select_from(stock_movement)).scalar_one() == 1
        assert (
            len(SqlAlchemyAuditLogRepository(session).list_entries(entity_type="stock_movement"))
            == 1
        )


# ---------------------------------------------------------------------------
# 6. Regression test: M6-01 Parts Catalogue alongside M6-02
# ---------------------------------------------------------------------------
def test_m6_01_parts_catalogue_regression_with_m6_02_stock(
    stock_client: TestClient,
) -> None:
    mgr_headers = _auth_header(stock_client, "manager.user")

    created = _create_part(
        stock_client,
        mgr_headers,
        sku="reg-001",
        part_name="HDMI Coupler",
        unit_of_measure="pcs",
        reorder_level="4.500",
    )
    assert created["sku"] == "REG-001"
    assert created["unit_of_measure"] == "PCS"

    dup = stock_client.post(
        "/api/v1/parts",
        headers=mgr_headers,
        json={
            "sku": "REG-001",
            "part_name": "Duplicate Part",
            "unit_of_measure": "PCS",
            "reorder_level": "1.000",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["code"] == "DUPLICATE_PART_SKU"

    shop = _create_shop_location(stock_client, mgr_headers, name="Main Shop")
    stock_client.post(
        "/api/v1/stock-balances/opening-stock",
        headers=mgr_headers,
        json={
            "part_id": created["part_id"],
            "stock_location_id": shop["stock_location_id"],
            "quantity": "7.000",
            "reason": "Opening stock for regression check",
        },
    )

    updated = stock_client.patch(
        f"/api/v1/parts/{created['part_id']}",
        headers=mgr_headers,
        json={"part_name": "Gold HDMI Coupler"},
    )
    assert updated.status_code == 200
    assert updated.json()["part_name"] == "Gold HDMI Coupler"

    balance = stock_client.get(
        f"/api/v1/stock-balances/parts/{created['part_id']}/locations/{shop['stock_location_id']}",
        headers=mgr_headers,
    )
    assert balance.status_code == 200
    assert balance.json()["part_name"] == "Gold HDMI Coupler"
    assert Decimal(balance.json()["quantity_on_hand"]) == Decimal("7.000")
