"""Unit, repository, service, BR-019, and rollback tests for M6-06 parts consumption."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, func, insert, select, update
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import hash_password
from app.db.base import Base
from app.models import domain  # noqa: F401
from app.models.domain import (
    customer,
    part_consumption,
    part_return,
    part_return_item,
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
from app.repositories.parts import SqlAlchemyPartRepository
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
from app.services.part_consumptions import PartConsumptionService
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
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


def _seed_consumption_env(db_session: Session) -> dict[str, object]:
    role_repo = SqlAlchemyRoleRepository(db_session)
    for role_def in STANDARD_ROLE_DEFINITIONS:
        role_repo.ensure_role(role_def.role_name, role_def.description)

    user_repo = SqlAlchemyStaffUserRepository(db_session)
    pw_hash = hash_password(TEST_STAFF_PASSWORD)

    manager = user_repo.create(
        full_name="Amal Manager",
        email="mgr@silverline.example.com",
        username="mgr.user",
        password_hash=pw_hash,
        phone="+94770000501",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    tech1 = user_repo.create(
        full_name="Kasun Tech",
        email="tech1@silverline.example.com",
        username="tech1.user",
        password_hash=pw_hash,
        phone="+94770000502",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    tech2 = user_repo.create(
        full_name="Ruwan Tech",
        email="tech2@silverline.example.com",
        username="tech2.user",
        password_hash=pw_hash,
        phone="+94770000503",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    desk = user_repo.create(
        full_name="Nimali Desk",
        email="desk@silverline.example.com",
        username="desk.user",
        password_hash=pw_hash,
        phone="+94770000504",
        roles=[StaffRole.FRONT_DESK],
        is_active=True,
    )
    leave_tech = user_repo.create(
        full_name="Leave Tech",
        email="leave@silverline.example.com",
        username="leave.tech",
        password_hash=pw_hash,
        phone="+94770000505",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )

    tech1_id = uuid.uuid4()
    tech2_id = uuid.uuid4()
    leave_tech_id = uuid.uuid4()
    db_session.execute(
        insert(technician).values(
            [
                {
                    "technician_id": tech1_id,
                    "user_id": tech1.user_id,
                    "employee_code": "TECH-601",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": tech2_id,
                    "user_id": tech2.user_id,
                    "employee_code": "TECH-602",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": leave_tech_id,
                    "user_id": leave_tech.user_id,
                    "employee_code": "TECH-603",
                    "employment_status": "ON_LEAVE",
                },
            ]
        )
    )

    cust_id = uuid.uuid4()
    db_session.execute(
        insert(customer).values(
            customer_id=cust_id,
            customer_code="CUST-6001",
            full_name="Lakmal Bandara",
            phone_primary="+94774445566",
        )
    )
    sr_id = uuid.uuid4()
    db_session.execute(
        insert(service_request).values(
            request_id=sr_id,
            request_number="SR-2026-6001",
            customer_id=cust_id,
            created_by_user_id=desk.user_id,
            service_category="MOBILE_REPAIR",
            request_channel="WALK_IN",
            reported_issue="Battery replacement",
            request_status="CONVERTED",
        )
    )
    job1_id = uuid.uuid4()
    job2_id = uuid.uuid4()
    now = datetime.now(UTC)
    db_session.execute(
        insert(service_job).values(
            [
                {
                    "job_id": job1_id,
                    "job_number": "JOB-2026-6001",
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
                    "job_number": "JOB-2026-6002",
                    "request_id": sr_id,
                    "created_by_user_id": manager.user_id,
                    "job_type": "DTV_REPAIR",
                    "service_mode": "ON_SITE",
                    "priority": "NORMAL",
                    "current_status": "ASSIGNED",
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
        sku="BAT-701",
        part_name="Li-Ion Battery",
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
        reference_note="Opening balance",
    )

    return {
        "manager": manager,
        "tech1": tech1,
        "tech2": tech2,
        "desk": desk,
        "leave_tech": leave_tech,
        "tech1_id": tech1_id,
        "tech2_id": tech2_id,
        "job1_id": job1_id,
        "job2_id": job2_id,
        "part_a": part_a,
        "shop": shop,
    }


def _issue_for_tech(
    db_session: Session,
    env: dict[str, object],
    *,
    tech_key: str = "tech1",
    job_key: str = "job1_id",
    qty: Decimal = Decimal("5.000"),
) -> PartIssueRecord:
    req_service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    created_req = req_service.create_part_request(
        actor=env[tech_key],  # type: ignore[arg-type]
        job_id=env[job_key],  # type: ignore[arg-type]
        items=[
            PartRequestItemDraft(
                part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                requested_quantity=qty,
            )
        ],
    )
    approved = req_service.review_part_request(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=created_req.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=created_req.items[0].request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=qty,
            )
        ],
    )
    issue_service = PartIssueService(SqlAlchemyPartIssueRepository(db_session))
    return issue_service.issue_parts(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
        items=[
            PartIssueItemDraft(
                request_item_id=approved.items[0].request_item_id,
                issued_quantity=qty,
            )
        ],
    )


def test_partial_and_full_consumption_does_not_double_deduct_shop_stock(
    db_session: Session,
) -> None:
    env = _seed_consumption_env(db_session)
    issued = _issue_for_tech(db_session, env, qty=Decimal("5.000"))
    issue_item_id = issued.items[0].issue_item_id

    # SHOP balance is 15.000 after M6-05 issued 5.000 from 20.000
    bal_before = Decimal(
        db_session.execute(
            select(stock_balance.c.quantity_on_hand).where(
                stock_balance.c.part_id == env["part_a"].part_id,  # type: ignore[attr-defined]
            )
        ).scalar_one()
    )
    assert bal_before == Decimal("15.000")

    service = PartConsumptionService(
        SqlAlchemyPartConsumptionRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )

    # 1. Partial consumption: 1.750 of 5.000
    c1 = service.record_consumption(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
        consumed_quantity=Decimal("1.750"),
        job_id=env["job1_id"],  # type: ignore[arg-type]
        notes="Installed primary unit",
        reference_code="CONS-01",
        client_ip="10.0.0.50",
    )
    assert c1.consumed_quantity == Decimal("1.750")
    assert c1.total_consumed_quantity == Decimal("1.750")
    assert c1.total_returned_quantity == Decimal("0.000")
    assert c1.outstanding_quantity == Decimal("3.250")
    assert c1.consumed_by_technician_id == env["tech1_id"]
    assert c1.recorded_by_user_id == env["tech1"].user_id  # type: ignore[attr-defined]
    assert c1.consumed_at.tzinfo == UTC
    assert c1.movement_id is not None
    assert c1.notes == "[REF:CONS-01] Installed primary unit"

    # Duplicate reference_code rejected with 409
    with pytest.raises(ConflictError) as exc_dup:
        service.record_consumption(
            actor=env["tech1"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("1.000"),
            reference_code="cons-01",
        )
    assert exc_dup.value.code == "DUPLICATE_PART_CONSUMPTION"

    # 2. Consume remaining 3.250
    c2 = service.record_consumption(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
        consumed_quantity=Decimal("3.250"),
    )
    assert c2.total_consumed_quantity == Decimal("5.000")
    assert c2.outstanding_quantity == Decimal("0.000")

    # 3. Further consumption after 0 outstanding -> 409 NO_OUTSTANDING_QUANTITY
    with pytest.raises(ConflictError) as exc_none:
        service.record_consumption(
            actor=env["tech1"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("0.001"),
        )
    assert exc_none.value.code == "NO_OUTSTANDING_QUANTITY"

    # Verify SHOP stock balance was NOT double-deducted (still 15.000!)
    bal_after = Decimal(
        db_session.execute(
            select(stock_balance.c.quantity_on_hand).where(
                stock_balance.c.part_id == env["part_a"].part_id,  # type: ignore[attr-defined]
            )
        ).scalar_one()
    )
    assert bal_after == Decimal("15.000")

    # Verify CONSUMPTION stock_movement rows and PART_CONSUMED audit logs
    mvs = (
        db_session.execute(
            select(stock_movement).where(stock_movement.c.movement_type == "CONSUMPTION")
        )
        .mappings()
        .all()
    )
    assert len(mvs) == 2
    for mv in mvs:
        assert mv["from_location_id"] == env["shop"].stock_location_id  # type: ignore[attr-defined]
        assert mv["to_location_id"] is None
        assert mv["related_job_id"] == env["job1_id"]
        assert mv["issue_item_id"] == issue_item_id
        assert mv["consumption_id"] is not None

    audits = db_session.execute(
        select(func.count()).select_from(AuditLog).where(AuditLog.action_type == "PART_CONSUMED")
    ).scalar_one()
    assert audits == 2


def test_outstanding_calculation_accounts_for_returned_quantities_br019(
    db_session: Session,
) -> None:
    """Verify BR-019: total_consumed + total_returned cannot exceed total_issued."""
    env = _seed_consumption_env(db_session)
    issued = _issue_for_tech(db_session, env, qty=Decimal("5.000"))
    issue_item_id = issued.items[0].issue_item_id

    # Simulate an existing return of 2.000 against this issue item
    ret_id = uuid.uuid4()
    db_session.execute(
        insert(part_return).values(
            part_return_id=ret_id,
            part_issue_id=issued.part_issue_id,
            returned_by_technician_id=env["tech1_id"],
            received_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
            returned_at=datetime.now(UTC),
        )
    )
    db_session.execute(
        insert(part_return_item).values(
            return_item_id=uuid.uuid4(),
            part_return_id=ret_id,
            issue_item_id=issue_item_id,
            returned_quantity=Decimal("2.000"),
            item_condition="GOOD",
        )
    )
    db_session.commit()

    service = PartConsumptionService(SqlAlchemyPartConsumptionRepository(db_session))
    outstanding = service.get_issue_item_outstanding(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
    )
    assert outstanding.issued_quantity == Decimal("5.000")
    assert outstanding.total_returned_quantity == Decimal("2.000")
    assert outstanding.outstanding_quantity == Decimal("3.000")

    # Consuming 3.001 fails BR-019
    with pytest.raises(BusinessRuleError) as exc_exceed:
        service.record_consumption(
            actor=env["tech1"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("3.001"),
        )
    assert exc_exceed.value.code == "CONSUMED_QUANTITY_EXCEEDS_OUTSTANDING"

    # Consuming exactly 3.000 succeeds
    rec = service.record_consumption(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
        consumed_quantity=Decimal("3.000"),
    )
    assert rec.outstanding_quantity == Decimal("0.000")


def test_authorization_ownership_job_and_quantity_validations(db_session: Session) -> None:
    env = _seed_consumption_env(db_session)
    issued = _issue_for_tech(db_session, env, qty=Decimal("4.000"))
    issue_item_id = issued.items[0].issue_item_id
    service = PartConsumptionService(SqlAlchemyPartConsumptionRepository(db_session))

    # Manager-only and Front Desk cannot record consumption
    for non_recorder in (env["manager"], env["desk"]):
        with pytest.raises(ForbiddenError) as exc_role:
            service.record_consumption(
                actor=non_recorder,  # type: ignore[arg-type]
                issue_item_id=issue_item_id,
                consumed_quantity=Decimal("1"),
            )
        assert exc_role.value.code == "INSUFFICIENT_PERMISSIONS"

    # Inactive staff user rejected
    t1: StaffUserRecord = env["tech1"]  # type: ignore[assignment]
    inactive_t1 = StaffUserRecord(
        user_id=t1.user_id,
        full_name=t1.full_name,
        email=t1.email,
        username=t1.username,
        password_hash=t1.password_hash,
        phone=t1.phone,
        is_active=False,
        roles=t1.roles,
        created_at=t1.created_at,
        last_login_at=t1.last_login_at,
    )
    with pytest.raises(ForbiddenError) as exc_inact:
        service.record_consumption(
            actor=inactive_t1,
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("1"),
        )
    assert exc_inact.value.code == "ACCOUNT_INACTIVE"

    # ON_LEAVE technician rejected
    with pytest.raises(ForbiddenError) as exc_leave:
        service.record_consumption(
            actor=env["leave_tech"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("1"),
        )
    assert exc_leave.value.code == "TECHNICIAN_NOT_ACTIVE"

    # Cross-technician consumption attempt rejected with 403
    with pytest.raises(ForbiddenError) as exc_cross:
        service.record_consumption(
            actor=env["tech2"],  # type: ignore[arg-type]
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("1"),
        )
    assert exc_cross.value.code == "ISSUE_ITEM_NOT_OWNED_BY_TECHNICIAN"

    # Mismatched optional job_id rejected
    with pytest.raises(BusinessRuleError) as exc_job_mismatch:
        service.record_consumption(
            actor=t1,
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("1"),
            job_id=env["job2_id"],  # type: ignore[arg-type]
        )
    assert exc_job_mismatch.value.code == "ISSUE_ITEM_JOB_MISMATCH"

    # Invalid quantities (zero, negative, NaN, Infinity, >3 decimal places)
    for bad_qty in (
        Decimal("0"),
        Decimal("-1"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("1.1234"),
    ):
        with pytest.raises(BusinessRuleError) as exc_qty:
            service.record_consumption(
                actor=t1,
                issue_item_id=issue_item_id,
                consumed_quantity=bad_qty,
            )
        assert exc_qty.value.code == "INVALID_CONSUMED_QUANTITY"

    # Ineligible job status (CLOSED) rejected
    db_session.execute(
        update(service_job)
        .where(service_job.c.job_id == env["job1_id"])
        .values(current_status="CLOSED")
    )
    db_session.commit()
    with pytest.raises(BusinessRuleError) as exc_closed:
        service.record_consumption(
            actor=t1,
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("1"),
        )
    assert exc_closed.value.code == "JOB_NOT_ELIGIBLE_FOR_CONSUMPTION"


def test_consumption_rollback_and_role_scoped_views(db_session: Session) -> None:
    env = _seed_consumption_env(db_session)
    issued1 = _issue_for_tech(db_session, env, tech_key="tech1", job_key="job1_id")
    issued2 = _issue_for_tech(db_session, env, tech_key="tech2", job_key="job2_id")
    repo = SqlAlchemyPartConsumptionRepository(db_session)
    service = PartConsumptionService(repo)

    # 1. Mid-transaction audit failure rolls back consumption & movement completely
    def _crash(_record) -> None:
        raise RuntimeError("Simulated consumption audit crash")

    with pytest.raises(RuntimeError, match="Simulated consumption audit crash"):
        repo.create(
            technician_user_id=env["tech1"].user_id,  # type: ignore[attr-defined]
            issue_item_id=issued1.items[0].issue_item_id,
            consumed_quantity=Decimal("2.000"),
            audit_callback=_crash,
        )

    assert db_session.execute(select(func.count()).select_from(part_consumption)).scalar_one() == 0
    assert (
        db_session.execute(
            select(func.count())
            .select_from(stock_movement)
            .where(stock_movement.c.movement_type == "CONSUMPTION")
        ).scalar_one()
        == 0
    )

    # 2. Record one consumption per technician and verify role-scoped visibility
    c1 = service.record_consumption(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issued1.items[0].issue_item_id,
        consumed_quantity=Decimal("2.000"),
    )
    c2 = service.record_consumption(
        actor=env["tech2"],  # type: ignore[arg-type]
        issue_item_id=issued2.items[0].issue_item_id,
        consumed_quantity=Decimal("1.500"),
    )

    # Manager sees both
    mgr_items, mgr_total = service.list_consumptions(actor=env["manager"])  # type: ignore[arg-type]
    assert mgr_total == 2
    assert {r.consumption_id for r in mgr_items} == {c1.consumption_id, c2.consumption_id}

    # Tech1 sees only c1, gets 404 for c2 (IDOR), and 403 when filtering by tech2_id
    t1_items, t1_total = service.list_consumptions(actor=env["tech1"])  # type: ignore[arg-type]
    assert t1_total == 1
    assert t1_items[0].consumption_id == c1.consumption_id

    with pytest.raises(NotFoundError) as exc_idor:
        service.get_consumption(actor=env["tech1"], consumption_id=c2.consumption_id)  # type: ignore[arg-type]
    assert exc_idor.value.code == "PART_CONSUMPTION_NOT_FOUND"

    with pytest.raises(ForbiddenError) as exc_probe:
        service.list_consumptions(
            actor=env["tech1"],  # type: ignore[arg-type]
            technician_id=env["tech2_id"],  # type: ignore[arg-type]
        )
    assert exc_probe.value.code == "CROSS_TECHNICIAN_ACCESS_FORBIDDEN"
