"""Unit, repository, service & ledger reconciliation tests for M6-09 inventory reports."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, insert, update
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import ForbiddenError, NotFoundError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import hash_password
from app.db.base import Base
from app.models import domain  # noqa: F401
from app.models.domain import (
    customer,
    part,
    service_job,
    service_request,
    technician,
    technician_assignment,
)
from app.repositories.inventory_reports import SqlAlchemyInventoryReportsRepository
from app.repositories.part_consumptions import SqlAlchemyPartConsumptionRepository
from app.repositories.part_issues import PartIssueItemDraft, SqlAlchemyPartIssueRepository
from app.repositories.part_requests import (
    PartRequestItemDecisionDraft,
    PartRequestItemDraft,
    SqlAlchemyPartRequestRepository,
)
from app.repositories.part_returns import PartReturnItemDraft, SqlAlchemyPartReturnRepository
from app.repositories.parts import SqlAlchemyPartRepository
from app.repositories.parts_reconciliation import SqlAlchemyPartsReconciliationRepository
from app.repositories.sqlalchemy_security import (
    SqlAlchemyRoleRepository,
    SqlAlchemyStaffUserRepository,
)
from app.repositories.staff_users import StaffUserRecord
from app.repositories.stock import (
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
)
from app.schemas.inventory_reports import LowStockSeverity
from app.schemas.part_requests import PartRequestItemDecision
from app.schemas.part_returns import PartReturnItemCondition
from app.schemas.parts_reconciliation import ReconciliationDiscrepancyType
from app.schemas.stock import StockAdjustmentDirection, StockMovementType
from app.services.inventory_reports import InventoryReportsService
from app.services.part_consumptions import PartConsumptionService
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
from app.services.part_returns import PartReturnService
from app.services.parts_reconciliation import PartsReconciliationService
from tests.conftest import TEST_STAFF_PASSWORD


@pytest.fixture()
def db_session() -> Iterator[Session]:
    """Create an isolated SQLite session with foreign keys enabled."""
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
    with factory() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


def _seed_full_ep06_lifecycle(db_session: Session) -> dict[str, object]:
    role_repo = SqlAlchemyRoleRepository(db_session)
    for role_def in STANDARD_ROLE_DEFINITIONS:
        role_repo.ensure_role(role_def.role_name, role_def.description)

    user_repo = SqlAlchemyStaffUserRepository(db_session)
    pw_hash = hash_password(TEST_STAFF_PASSWORD)

    manager = user_repo.create(
        full_name="Amal Manager",
        email="mgr.m609@silverline.example.com",
        username="mgr.m609",
        password_hash=pw_hash,
        phone="+94770001201",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    tech1 = user_repo.create(
        full_name="Kasun Tech",
        email="tech1.m609@silverline.example.com",
        username="tech1.m609",
        password_hash=pw_hash,
        phone="+94770001202",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    desk = user_repo.create(
        full_name="Nimali Desk",
        email="desk.m609@silverline.example.com",
        username="desk.m609",
        password_hash=pw_hash,
        phone="+94770001203",
        roles=[StaffRole.FRONT_DESK],
        is_active=True,
    )

    tech1_id = uuid.uuid4()
    db_session.execute(
        insert(technician).values(
            technician_id=tech1_id,
            user_id=tech1.user_id,
            employee_code="TECH-909",
            employment_status="ACTIVE",
        )
    )

    cust_id = uuid.uuid4()
    db_session.execute(
        insert(customer).values(
            customer_id=cust_id,
            customer_code="CUST-M609",
            full_name="Sunil Jayawardena",
            phone_primary="+94771112233",
        )
    )
    sr_id = uuid.uuid4()
    db_session.execute(
        insert(service_request).values(
            request_id=sr_id,
            request_number="SR-2026-M609",
            customer_id=cust_id,
            created_by_user_id=desk.user_id,
            service_category="MOBILE_REPAIR",
            request_channel="WALK_IN",
            reported_issue="Full lifecycle report test",
            request_status="CONVERTED",
        )
    )
    job1_id = uuid.uuid4()
    now = datetime.now(UTC)
    db_session.execute(
        insert(service_job).values(
            job_id=job1_id,
            job_number="JOB-2026-M609",
            request_id=sr_id,
            created_by_user_id=manager.user_id,
            job_type="MOBILE_REPAIR",
            service_mode="IN_STORE",
            priority="HIGH",
            current_status="IN_PROGRESS",
            received_at=now,
        )
    )
    db_session.execute(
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
    db_session.commit()

    part_repo = SqlAlchemyPartRepository(db_session)
    part_healthy = part_repo.create(
        sku="BAT-909A",
        part_name="Healthy Stock Battery",
        unit_of_measure="PCS",
        reorder_level=Decimal("5.000"),
    )
    part_low = part_repo.create(
        sku="SCR-909B",
        part_name="Low Stock Screen",
        unit_of_measure="PCS",
        reorder_level=Decimal("10.000"),
    )
    part_zero = part_repo.create(
        sku="CHG-909C",
        part_name="Out of Stock Charger",
        unit_of_measure="PCS",
        reorder_level=Decimal("4.000"),
    )
    part_inactive = part_repo.create(
        sku="OLD-909D",
        part_name="Inactive Legacy Part",
        unit_of_measure="PCS",
        reorder_level=Decimal("5.000"),
    )
    db_session.execute(
        update(part).where(part.c.part_id == part_inactive.part_id).values(is_active=False)
    )
    db_session.commit()

    loc_repo = SqlAlchemyStockLocationRepository(db_session)
    bal_repo = SqlAlchemyStockBalanceRepository(db_session)
    shop = loc_repo.create(location_name="Common Shop Store")

    # Opening stock: healthy=20 (adj +5, -3 => 22), low=6 (below reorder 10), zero=no opening bal
    bal_repo.record_opening_stock(
        part_id=part_healthy.part_id,
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("20.000"),
        performed_by_user_id=manager.user_id,
        reference_note="Opening battery stock",
    )
    bal_repo.record_adjustment(
        part_id=part_healthy.part_id,
        stock_location_id=shop.stock_location_id,
        direction=StockAdjustmentDirection.INCREASE,
        quantity=Decimal("5.000"),
        performed_by_user_id=manager.user_id,
        reference_note="Supplier top-up",
    )
    bal_repo.record_adjustment(
        part_id=part_healthy.part_id,
        stock_location_id=shop.stock_location_id,
        direction=StockAdjustmentDirection.DECREASE,
        quantity=Decimal("3.000"),
        performed_by_user_id=manager.user_id,
        reference_note="Audit correction",
    )
    bal_repo.record_opening_stock(
        part_id=part_low.part_id,
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("6.000"),
        performed_by_user_id=manager.user_id,
        reference_note="Opening screen stock",
    )

    # Full M6-03..M6-08 lifecycle on part_healthy:
    # Issue 6 -> SHOP = 16; Consume 2 -> SHOP = 16; Return 1 GOOD + 1 DAMAGED -> SHOP = 17;
    # Discrepancy write-off 1 LOST -> SHOP = 17; Remaining technician custody = 1.000!
    req_svc = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    req = req_svc.create_part_request(
        actor=tech1,
        job_id=job1_id,
        items=[
            PartRequestItemDraft(
                part_id=part_healthy.part_id,
                requested_quantity=Decimal("6.000"),
            )
        ],
    )
    approved = req_svc.review_part_request(
        actor=manager,
        part_request_id=req.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=req.items[0].request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=Decimal("6.000"),
            )
        ],
    )
    issued = PartIssueService(SqlAlchemyPartIssueRepository(db_session)).issue_parts(
        actor=manager,
        part_request_id=approved.part_request_id,
        items=[
            PartIssueItemDraft(
                request_item_id=approved.items[0].request_item_id,
                issued_quantity=Decimal("6.000"),
            )
        ],
    )
    issue_item_id = issued.items[0].issue_item_id
    PartConsumptionService(SqlAlchemyPartConsumptionRepository(db_session)).record_consumption(
        actor=tech1,
        issue_item_id=issue_item_id,
        consumed_quantity=Decimal("2.000"),
    )
    PartReturnService(SqlAlchemyPartReturnRepository(db_session)).record_return(
        actor=tech1,
        part_issue_id=issued.part_issue_id,
        items=[
            PartReturnItemDraft(
                issue_item_id=issue_item_id,
                returned_quantity=Decimal("1.000"),
                item_condition=PartReturnItemCondition.GOOD,
            ),
            PartReturnItemDraft(
                issue_item_id=issue_item_id,
                returned_quantity=Decimal("1.000"),
                item_condition=PartReturnItemCondition.DAMAGED,
            ),
        ],
    )
    PartsReconciliationService(
        SqlAlchemyPartsReconciliationRepository(db_session)
    ).record_discrepancy_adjustment(
        actor=manager,
        issue_item_id=issue_item_id,
        adjustment_quantity=Decimal("1.000"),
        discrepancy_type=ReconciliationDiscrepancyType.LOST,
        reason="Lost single battery on field site",
    )

    return {
        "manager": manager,
        "tech1": tech1,
        "desk": desk,
        "tech1_id": tech1_id,
        "job1_id": job1_id,
        "part_healthy": part_healthy,
        "part_low": part_low,
        "part_zero": part_zero,
        "part_inactive": part_inactive,
        "shop": shop,
        "issue_item_id": issue_item_id,
    }


def test_movement_ledger_filters_and_reports_reconcile_across_full_ep06_lifecycle(
    db_session: Session,
) -> None:
    """Verify ledger traceability, filters, stock-by-location, custody & low-stock."""
    env = _seed_full_ep06_lifecycle(db_session)
    svc = InventoryReportsService(
        SqlAlchemyInventoryReportsRepository(db_session),
        SqlAlchemyPartsReconciliationRepository(db_session),
    )
    mgr = env["manager"]
    part_healthy = env["part_healthy"]
    part_low = env["part_low"]
    part_zero = env["part_zero"]
    shop = env["shop"]

    # 1. Total movements for part_healthy: RECEIPT + 2 ADJ + ISSUE + CONS + RET + DMG + LOST = 8
    mvs, total = svc.list_stock_movements(
        actor=mgr,  # type: ignore[arg-type]
        part_id=part_healthy.part_id,  # type: ignore[attr-defined]
    )
    assert total == 8
    types_present = {m.movement_type for m in mvs}
    assert types_present == {
        StockMovementType.RECEIPT,
        StockMovementType.ADJUSTMENT,
        StockMovementType.ISSUE,
        StockMovementType.CONSUMPTION,
        StockMovementType.RETURN,
        StockMovementType.DAMAGE,
    }

    # Detail lookup returns full part/job/technician/user metadata
    issue_mv = next(m for m in mvs if m.movement_type == StockMovementType.ISSUE)
    detail = svc.get_stock_movement(actor=mgr, movement_id=issue_mv.movement_id)  # type: ignore[arg-type]
    assert detail.sku == "BAT-909A"
    assert detail.job_number == "JOB-2026-M609"
    assert detail.technician_id == env["tech1_id"]
    assert detail.performed_by_user_name == "Amal Manager"

    # Filter by technician_id, job_id, movement_type, location, and date range
    tech_mvs, tech_total = svc.list_stock_movements(
        actor=mgr,  # type: ignore[arg-type]
        technician_id=env["tech1_id"],  # type: ignore[arg-type]
    )
    assert tech_total == 5  # ISSUE, CONSUMPTION, RETURN, DAMAGE, LOST ADJUST

    job_mvs, job_total = svc.list_stock_movements(
        actor=mgr,  # type: ignore[arg-type]
        job_id=env["job1_id"],  # type: ignore[arg-type]
        movement_type=StockMovementType.CONSUMPTION,
    )
    assert job_total == 1
    assert job_mvs[0].quantity == Decimal("2.000")

    now = datetime.now(UTC)
    future_mvs, future_total = svc.list_stock_movements(
        actor=mgr,  # type: ignore[arg-type]
        start_inclusive_utc=now + timedelta(days=1),
    )
    assert future_total == 0
    assert future_mvs == []

    # 2. Stock-by-location report reconciles EXACTLY with stock_balance (delta == 0.000)
    loc_rows, loc_total = svc.get_stock_by_location_report(
        actor=mgr,  # type: ignore[arg-type]
        stock_location_id=shop.stock_location_id,  # type: ignore[attr-defined]
    )
    assert loc_total == 2
    by_sku = {r.sku: r for r in loc_rows}
    assert by_sku["BAT-909A"].quantity_on_hand == Decimal("17.000")
    assert by_sku["BAT-909A"].ledger_net_quantity == Decimal("17.000")
    assert by_sku["BAT-909A"].reconciliation_delta == Decimal("0.000")
    assert by_sku["BAT-909A"].is_balanced is True
    assert by_sku["BAT-909A"].outstanding_custody_quantity == Decimal("1.000")
    assert by_sku["BAT-909A"].is_low_stock is False

    assert by_sku["SCR-909B"].quantity_on_hand == Decimal("6.000")
    assert by_sku["SCR-909B"].ledger_net_quantity == Decimal("6.000")
    assert by_sku["SCR-909B"].is_balanced is True
    assert by_sku["SCR-909B"].is_low_stock is True

    # 3. Technician custody report matches M6-08 (1.000 unresolved for tech1)
    custody = svc.get_technician_custody_report(actor=mgr)  # type: ignore[arg-type]
    assert custody.total_technicians == 1
    assert custody.total_unresolved_items == 1
    assert custody.total_outstanding_quantity == Decimal("1.000")

    # 4. Low-stock report returns part_low (shortfall 4) & part_zero (OUT_OF_STOCK, shortfall 4),
    #    excluding part_healthy (17 > 5) and part_inactive (is_active=False)
    low_rows, low_total = svc.get_low_stock_report(actor=mgr)  # type: ignore[arg-type]
    assert low_total == 2
    low_by_sku = {r.sku: r for r in low_rows}
    assert set(low_by_sku.keys()) == {part_low.sku, part_zero.sku}  # type: ignore[attr-defined]
    assert low_by_sku["CHG-909C"].severity == LowStockSeverity.OUT_OF_STOCK
    assert low_by_sku["CHG-909C"].has_balance_record is False
    assert low_by_sku["CHG-909C"].shortfall_quantity == Decimal("4.000")
    assert low_by_sku["SCR-909B"].severity == LowStockSeverity.BELOW_REORDER_LEVEL
    assert low_by_sku["SCR-909B"].shortfall_quantity == Decimal("4.000")

    oos_rows, oos_total = svc.get_low_stock_report(actor=mgr, out_of_stock_only=True)  # type: ignore[arg-type]
    assert oos_total == 1
    assert oos_rows[0].sku == "CHG-909C"


def test_authorization_and_missing_movement_errors(db_session: Session) -> None:
    env = _seed_full_ep06_lifecycle(db_session)
    svc = InventoryReportsService(
        SqlAlchemyInventoryReportsRepository(db_session),
        SqlAlchemyPartsReconciliationRepository(db_session),
    )

    # Technicians & Front Desk cannot access organization-wide stock ledger or inventory reports
    for unauthorized in (env["tech1"], env["desk"]):
        with pytest.raises(ForbiddenError) as exc_mv:
            svc.list_stock_movements(actor=unauthorized)  # type: ignore[arg-type]
        assert exc_mv.value.code == "INSUFFICIENT_PERMISSIONS"

        with pytest.raises(ForbiddenError):
            svc.get_stock_by_location_report(actor=unauthorized)  # type: ignore[arg-type]

        with pytest.raises(ForbiddenError):
            svc.get_low_stock_report(actor=unauthorized)  # type: ignore[arg-type]

        with pytest.raises(ForbiddenError):
            svc.get_technician_custody_report(actor=unauthorized)  # type: ignore[arg-type]

    # Inactive Manager rejected
    mgr: StaffUserRecord = env["manager"]  # type: ignore[assignment]
    inactive_mgr = StaffUserRecord(
        user_id=mgr.user_id,
        full_name=mgr.full_name,
        email=mgr.email,
        username=mgr.username,
        password_hash=mgr.password_hash,
        phone=mgr.phone,
        is_active=False,
        roles=mgr.roles,
        created_at=mgr.created_at,
        last_login_at=mgr.last_login_at,
    )
    with pytest.raises(ForbiddenError) as exc_inact:
        svc.list_stock_movements(actor=inactive_mgr)
    assert exc_inact.value.code == "ACCOUNT_INACTIVE"

    # Missing movement ID -> 404 STOCK_MOVEMENT_NOT_FOUND
    with pytest.raises(NotFoundError) as exc_nf:
        svc.get_stock_movement(actor=mgr, movement_id=uuid.uuid4())
    assert exc_nf.value.code == "STOCK_MOVEMENT_NOT_FOUND"
