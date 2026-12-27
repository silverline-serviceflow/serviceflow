"""Unit, repository, service, discrepancy, closure-gate & rollback tests for M6-08."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, func, insert, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import hash_password
from app.db.base import Base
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
from app.repositories.part_consumptions import SqlAlchemyPartConsumptionRepository
from app.repositories.part_issues import (
    PartIssueItemDraft,
    PartIssueRecord,
    SqlAlchemyPartIssueRepository,
)
from app.repositories.part_requests import (
    PartRequestItemDecisionDraft,
    PartRequestItemDraft,
    SqlAlchemyPartRequestRepository,
)
from app.repositories.part_returns import PartReturnItemDraft, SqlAlchemyPartReturnRepository
from app.repositories.parts import SqlAlchemyPartRepository
from app.repositories.parts_reconciliation import SqlAlchemyPartsReconciliationRepository
from app.repositories.sqlalchemy_security import (
    SqlAlchemyAuditLogRepository,
    SqlAlchemyRoleRepository,
    SqlAlchemyStaffUserRepository,
)
from app.repositories.staff_users import StaffUserRecord
from app.repositories.stock import (
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
)
from app.schemas.part_requests import PartRequestItemDecision
from app.schemas.part_returns import PartReturnItemCondition
from app.schemas.parts_reconciliation import ReconciliationDiscrepancyType
from app.schemas.stock import StockMovementType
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


def _seed_recon_env(db_session: Session) -> dict[str, object]:
    role_repo = SqlAlchemyRoleRepository(db_session)
    for role_def in STANDARD_ROLE_DEFINITIONS:
        role_repo.ensure_role(role_def.role_name, role_def.description)

    user_repo = SqlAlchemyStaffUserRepository(db_session)
    pw_hash = hash_password(TEST_STAFF_PASSWORD)

    manager = user_repo.create(
        full_name="Amal Manager",
        email="mgr.rec@silverline.example.com",
        username="mgr.rec",
        password_hash=pw_hash,
        phone="+94770001001",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    tech1 = user_repo.create(
        full_name="Kasun Tech",
        email="tech1.rec@silverline.example.com",
        username="tech1.rec",
        password_hash=pw_hash,
        phone="+94770001002",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    tech2 = user_repo.create(
        full_name="Ruwan Tech",
        email="tech2.rec@silverline.example.com",
        username="tech2.rec",
        password_hash=pw_hash,
        phone="+94770001003",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    desk = user_repo.create(
        full_name="Nimali Desk",
        email="desk.rec@silverline.example.com",
        username="desk.rec",
        password_hash=pw_hash,
        phone="+94770001004",
        roles=[StaffRole.FRONT_DESK],
        is_active=True,
    )

    tech1_id = uuid.uuid4()
    tech2_id = uuid.uuid4()
    db_session.execute(
        insert(technician).values(
            [
                {
                    "technician_id": tech1_id,
                    "user_id": tech1.user_id,
                    "employee_code": "TECH-R01",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": tech2_id,
                    "user_id": tech2.user_id,
                    "employee_code": "TECH-R02",
                    "employment_status": "ACTIVE",
                },
            ]
        )
    )

    cust_id = uuid.uuid4()
    db_session.execute(
        insert(customer).values(
            customer_id=cust_id,
            customer_code="CUST-R001",
            full_name="Tharindu Fernando",
            phone_primary="+94776667788",
        )
    )
    sr_id = uuid.uuid4()
    db_session.execute(
        insert(service_request).values(
            request_id=sr_id,
            request_number="SR-2026-R001",
            customer_id=cust_id,
            created_by_user_id=desk.user_id,
            service_category="MOBILE_REPAIR",
            request_channel="WALK_IN",
            reported_issue="Motherboard and battery service",
            request_status="CONVERTED",
        )
    )
    job1_id = uuid.uuid4()
    job2_id = uuid.uuid4()
    job_no_parts_id = uuid.uuid4()
    now = datetime.now(UTC)
    db_session.execute(
        insert(service_job).values(
            [
                {
                    "job_id": job1_id,
                    "job_number": "JOB-2026-R001",
                    "request_id": sr_id,
                    "created_by_user_id": manager.user_id,
                    "job_type": "MOBILE_REPAIR",
                    "service_mode": "IN_STORE",
                    "priority": "HIGH",
                    "current_status": "IN_PROGRESS",
                    "received_at": now,
                },
                {
                    "job_id": job2_id,
                    "job_number": "JOB-2026-R002",
                    "request_id": sr_id,
                    "created_by_user_id": manager.user_id,
                    "job_type": "DTV_REPAIR",
                    "service_mode": "ON_SITE",
                    "priority": "NORMAL",
                    "current_status": "ASSIGNED",
                    "received_at": now,
                },
                {
                    "job_id": job_no_parts_id,
                    "job_number": "JOB-2026-R003",
                    "request_id": sr_id,
                    "created_by_user_id": manager.user_id,
                    "job_type": "OTHER",
                    "service_mode": "IN_STORE",
                    "priority": "LOW",
                    "current_status": "COMPLETED",
                    "received_at": now,
                },
            ]
        )
    )
    db_session.execute(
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
    db_session.commit()

    part_repo = SqlAlchemyPartRepository(db_session)
    part_a = part_repo.create(
        sku="BAT-R01",
        part_name="Replacement Battery",
        unit_of_measure="PCS",
        reorder_level=Decimal("3.000"),
    )
    loc_repo = SqlAlchemyStockLocationRepository(db_session)
    bal_repo = SqlAlchemyStockBalanceRepository(db_session)
    shop = loc_repo.create(location_name="Common Shop Store")
    bal_repo.record_opening_stock(
        part_id=part_a.part_id,
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("20.000"),
        performed_by_user_id=manager.user_id,
        reference_note="Opening stock",
    )

    return {
        "manager": manager,
        "tech1": tech1,
        "tech2": tech2,
        "desk": desk,
        "tech1_id": tech1_id,
        "tech2_id": tech2_id,
        "job1_id": job1_id,
        "job2_id": job2_id,
        "job_no_parts_id": job_no_parts_id,
        "part_a": part_a,
        "shop": shop,
    }


def _issue_for_tech(
    db_session: Session,
    env: dict[str, object],
    *,
    tech_key: str = "tech1",
    job_key: str = "job1_id",
    qty: Decimal = Decimal("6.000"),
) -> PartIssueRecord:
    req_svc = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    req = req_svc.create_part_request(
        actor=env[tech_key],  # type: ignore[arg-type]
        job_id=env[job_key],  # type: ignore[arg-type]
        items=[
            PartRequestItemDraft(
                part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                requested_quantity=qty,
            )
        ],
    )
    approved = req_svc.review_part_request(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=req.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=req.items[0].request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=qty,
            )
        ],
    )
    return PartIssueService(SqlAlchemyPartIssueRepository(db_session)).issue_parts(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
        items=[
            PartIssueItemDraft(
                request_item_id=approved.items[0].request_item_id,
                issued_quantity=qty,
            )
        ],
    )


def _shop_balance(db_session: Session, part_id: uuid.UUID, shop_id: uuid.UUID) -> Decimal:
    return Decimal(
        db_session.execute(
            select(stock_balance.c.quantity_on_hand).where(
                stock_balance.c.part_id == part_id,
                stock_balance.c.stock_location_id == shop_id,
            )
        ).scalar_one()
    )


def test_full_traceable_reconciliation_discrepancy_and_job_closure_gate(
    db_session: Session,
) -> None:
    """Verify issued - consumed - returned - adjusted, traceability, & M4 closure gate."""
    env = _seed_recon_env(db_session)
    issued = _issue_for_tech(db_session, env, qty=Decimal("6.000"))
    issue_item_id = issued.items[0].issue_item_id
    part_a_id = env["part_a"].part_id  # type: ignore[attr-defined]
    shop_id = env["shop"].stock_location_id  # type: ignore[attr-defined]

    cons_svc = PartConsumptionService(SqlAlchemyPartConsumptionRepository(db_session))
    ret_svc = PartReturnService(SqlAlchemyPartReturnRepository(db_session))
    rec_svc = PartsReconciliationService(
        SqlAlchemyPartsReconciliationRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )

    # Consume 2.000, return 1.000 GOOD + 1.000 DAMAGED -> 2.000 outstanding; SHOP = 15.000
    cons_svc.record_consumption(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
        consumed_quantity=Decimal("2.000"),
    )
    ret_svc.record_return(
        actor=env["tech1"],  # type: ignore[arg-type]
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
    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("15.000")

    # 1. Custody report & unresolved issues show 2.000 outstanding
    custody = rec_svc.get_technician_custody_report(actor=env["manager"])  # type: ignore[arg-type]
    assert len(custody) == 1
    assert custody[0].total_outstanding_quantity == Decimal("2.000")
    assert custody[0].unresolved_issue_items == 1

    unresolved_issues, total_unres = rec_svc.list_unresolved_issues(
        actor=env["manager"],  # type: ignore[arg-type]
    )
    assert total_unres == 1
    assert unresolved_issues[0].part_issue_id == issued.part_issue_id
    assert unresolved_issues[0].total_outstanding_quantity == Decimal("2.000")

    # 2. Job closure gate MUST block job1 (2.000 outstanding) and allow job_no_parts
    check_blocked = rec_svc.check_job_closure_reconciliation(
        actor=env["manager"],  # type: ignore[arg-type]
        job_id=env["job1_id"],  # type: ignore[arg-type]
    )
    assert check_blocked.can_close_job is False
    assert check_blocked.total_outstanding_quantity == Decimal("2.000")
    assert check_blocked.blocking_reason is not None

    with pytest.raises(ConflictError) as exc_gate:
        rec_svc.assert_job_reconciled_for_closure(job_id=env["job1_id"])  # type: ignore[arg-type]
    assert exc_gate.value.code == "JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS"

    no_parts_gate = rec_svc.assert_job_reconciled_for_closure(
        job_id=env["job_no_parts_id"],  # type: ignore[arg-type]
    )
    assert no_parts_gate.can_close_job is True
    assert no_parts_gate.total_issue_items == 0

    # 3. Manager resolves 1.250 as LOST and 0.750 as DAMAGED_WRITE_OFF -> 0.000 outstanding
    adj1 = rec_svc.record_discrepancy_adjustment(
        actor=env["manager"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
        adjustment_quantity=Decimal("1.250"),
        discrepancy_type=ReconciliationDiscrepancyType.LOST,
        reason="Lost in transit during field visit",
        reference_code="REC-01",
        client_ip="10.0.0.81",
    )
    assert adj1.movement_type == StockMovementType.ADJUSTMENT
    assert adj1.outstanding_quantity == Decimal("0.750")
    assert adj1.is_reconciled is False

    # Duplicate reference_code rejected
    with pytest.raises(ConflictError) as exc_dup:
        rec_svc.record_discrepancy_adjustment(
            actor=env["manager"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            adjustment_quantity=Decimal("0.500"),
            discrepancy_type=ReconciliationDiscrepancyType.LOST,
            reason="Duplicate retry",
            reference_code="rec-01",
        )
    assert exc_dup.value.code == "DUPLICATE_RECONCILIATION_ADJUSTMENT"

    # Excess adjustment rejected (0.751 > 0.750)
    with pytest.raises(BusinessRuleError) as exc_over:
        rec_svc.record_discrepancy_adjustment(
            actor=env["manager"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            adjustment_quantity=Decimal("0.751"),
            discrepancy_type=ReconciliationDiscrepancyType.DAMAGED_WRITE_OFF,
            reason="Exceeds remaining",
        )
    assert exc_over.value.code == "ADJUSTMENT_QUANTITY_EXCEEDS_OUTSTANDING"

    adj2 = rec_svc.record_discrepancy_adjustment(
        actor=env["manager"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
        adjustment_quantity=Decimal("0.750"),
        discrepancy_type=ReconciliationDiscrepancyType.DAMAGED_WRITE_OFF,
        reason="Destroyed unit verified by manager",
    )
    assert adj2.movement_type == StockMovementType.DAMAGE
    assert adj2.outstanding_quantity == Decimal("0.000")
    assert adj2.is_reconciled is True

    # SHOP stock balance MUST remain 15.000 (not double-deducted and not restocked)
    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("15.000")

    # 4. Once reconciled, M6-06 consume, M6-07 return & M6-08 adjust cannot go negative
    with pytest.raises(ConflictError) as exc_cons_zero:
        cons_svc.record_consumption(
            actor=env["tech1"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("0.500"),
        )
    assert exc_cons_zero.value.code == "NO_OUTSTANDING_QUANTITY"

    with pytest.raises(ConflictError) as exc_ret_zero:
        ret_svc.record_return(
            actor=env["tech1"],  # type: ignore[arg-type]
            part_issue_id=issued.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=issue_item_id,
                    returned_quantity=Decimal("0.500"),
                    item_condition=PartReturnItemCondition.GOOD,
                )
            ],
        )
    assert exc_ret_zero.value.code == "NO_OUTSTANDING_QUANTITY"

    with pytest.raises(ConflictError) as exc_adj_zero:
        rec_svc.record_discrepancy_adjustment(
            actor=env["manager"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            adjustment_quantity=Decimal("0.500"),
            discrepancy_type=ReconciliationDiscrepancyType.OTHER_ADJUSTMENT,
            reason="Already reconciled",
        )
    assert exc_adj_zero.value.code == "NO_OUTSTANDING_QUANTITY"

    # 5. Full traceability detail contains 1 consumption, 2 returns, and 2 adjustments
    detail = rec_svc.get_reconciliation_item_detail(
        actor=env["manager"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
    )
    assert detail.is_reconciled is True
    assert detail.issued_quantity == Decimal("6.000")
    assert detail.total_consumed_quantity == Decimal("2.000")
    assert detail.returned_good_quantity == Decimal("1.000")
    assert detail.returned_damaged_quantity == Decimal("1.000")
    assert detail.total_adjusted_quantity == Decimal("2.000")
    assert detail.outstanding_quantity == Decimal("0.000")
    assert len(detail.consumptions) == 1
    assert len(detail.returns) == 2
    assert len(detail.adjustments) == 2

    # 6. Job closure gate now PASSES!
    gate_ok = rec_svc.assert_job_reconciled_for_closure(job_id=env["job1_id"])  # type: ignore[arg-type]
    assert gate_ok.can_close_job is True
    assert gate_ok.blocking_reason is None

    # Audit logs recorded
    audits = db_session.execute(
        select(func.count())
        .select_from(AuditLog)
        .where(AuditLog.action_type == "PART_RECONCILIATION_ADJUSTED")
    ).scalar_one()
    assert audits == 2


def test_authorization_idor_validation_and_rollback(db_session: Session) -> None:
    env = _seed_recon_env(db_session)
    issued1 = _issue_for_tech(
        db_session, env, tech_key="tech1", job_key="job1_id", qty=Decimal("4.000")
    )
    issued2 = _issue_for_tech(
        db_session, env, tech_key="tech2", job_key="job2_id", qty=Decimal("3.000")
    )
    line1 = issued1.items[0].issue_item_id
    line2 = issued2.items[0].issue_item_id
    repo = SqlAlchemyPartsReconciliationRepository(db_session)
    svc = PartsReconciliationService(repo)

    # Technicians & Front Desk cannot record discrepancy adjustments
    for non_mgr in (env["tech1"], env["desk"]):
        with pytest.raises(ForbiddenError) as exc_adj:
            svc.record_discrepancy_adjustment(
                actor=non_mgr,  # type: ignore[arg-type]
                issue_item_id=line1,
                adjustment_quantity=Decimal("1.000"),
                discrepancy_type=ReconciliationDiscrepancyType.LOST,
                reason="Unauthorized attempt",
            )
        assert exc_adj.value.code == "INSUFFICIENT_PERMISSIONS"

    # Front Desk cannot view reconciliation
    with pytest.raises(ForbiddenError):
        svc.list_reconciliation_items(actor=env["desk"])  # type: ignore[arg-type]

    # Inactive Manager cannot adjust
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
        svc.record_discrepancy_adjustment(
            actor=inactive_mgr,
            issue_item_id=line1,
            adjustment_quantity=Decimal("1.000"),
            discrepancy_type=ReconciliationDiscrepancyType.LOST,
            reason="Inactive manager attempt",
        )
    assert exc_inact.value.code == "ACCOUNT_INACTIVE"

    # Cross-technician IDOR protection (404 on detail & job closure check; 403 on tech filter)
    with pytest.raises(NotFoundError):
        svc.get_reconciliation_item_detail(
            actor=env["tech1"],  # type: ignore[arg-type]
            issue_item_id=line2,
        )
    with pytest.raises(NotFoundError):
        svc.check_job_closure_reconciliation(
            actor=env["tech1"],  # type: ignore[arg-type]
            job_id=env["job2_id"],  # type: ignore[arg-type]
        )
    with pytest.raises(ForbiddenError) as exc_cross:
        svc.get_technician_custody_report(
            actor=env["tech1"],  # type: ignore[arg-type]
            technician_id=env["tech2_id"],  # type: ignore[arg-type]
        )
    assert exc_cross.value.code == "CROSS_TECHNICIAN_ACCESS_FORBIDDEN"

    # Invalid quantities & reasons
    for bad_qty in (Decimal("0"), Decimal("-1"), Decimal("NaN"), Decimal("1.1234")):
        with pytest.raises(BusinessRuleError) as exc_qty:
            svc.record_discrepancy_adjustment(
                actor=mgr,
                issue_item_id=line1,
                adjustment_quantity=bad_qty,
                discrepancy_type=ReconciliationDiscrepancyType.LOST,
                reason="Valid reason text",
            )
        assert exc_qty.value.code == "INVALID_ADJUSTMENT_QUANTITY"

    for bad_reason in ("tiny", "[REF:FAKE] reason", "[RECON:LOST] reason", "bad\x00reason"):
        with pytest.raises(BusinessRuleError) as exc_rsn:
            svc.record_discrepancy_adjustment(
                actor=mgr,
                issue_item_id=line1,
                adjustment_quantity=Decimal("1.000"),
                discrepancy_type=ReconciliationDiscrepancyType.LOST,
                reason=bad_reason,
            )
        assert exc_rsn.value.code == "INVALID_DISCREPANCY_REASON"

    # Mid-transaction rollback leaves zero discrepancy movements
    def _crash(_rec) -> None:
        raise RuntimeError("Simulated reconciliation audit crash")

    with pytest.raises(RuntimeError, match="Simulated reconciliation audit crash"):
        repo.create_discrepancy_adjustment(
            manager_user_id=mgr.user_id,
            manager_user_name=mgr.full_name,
            issue_item_id=line1,
            adjustment_quantity=Decimal("1.000"),
            discrepancy_type=ReconciliationDiscrepancyType.LOST,
            reason="Rollback verification",
            audit_callback=_crash,
        )

    adj_count = db_session.execute(
        select(func.count())
        .select_from(stock_movement)
        .where(
            stock_movement.c.issue_item_id == line1,
            stock_movement.c.movement_type.in_(["ADJUSTMENT", "DAMAGE"]),
            stock_movement.c.return_item_id.is_(None),
            stock_movement.c.consumption_id.is_(None),
        )
    ).scalar_one()
    assert adj_count == 0
