"""Unit, repository, service, condition-policy, BR-019, and rollback tests for M6-07 returns."""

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
from app.repositories.part_returns import PartReturnItemDraft, SqlAlchemyPartReturnRepository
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
from app.schemas.part_returns import PartReturnItemCondition
from app.schemas.stock import StockMovementType
from app.services.part_consumptions import PartConsumptionService
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
from app.services.part_returns import PartReturnService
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


def _seed_return_env(db_session: Session) -> dict[str, object]:
    role_repo = SqlAlchemyRoleRepository(db_session)
    for role_def in STANDARD_ROLE_DEFINITIONS:
        role_repo.ensure_role(role_def.role_name, role_def.description)

    user_repo = SqlAlchemyStaffUserRepository(db_session)
    pw_hash = hash_password(TEST_STAFF_PASSWORD)

    manager1 = user_repo.create(
        full_name="Amal Manager",
        email="mgr1.ret@silverline.example.com",
        username="mgr1.ret",
        password_hash=pw_hash,
        phone="+94770000801",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    manager2 = user_repo.create(
        full_name="Saman Manager",
        email="mgr2.ret@silverline.example.com",
        username="mgr2.ret",
        password_hash=pw_hash,
        phone="+94770000802",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    inactive_mgr = user_repo.create(
        full_name="Inactive Manager",
        email="inact.mgr@silverline.example.com",
        username="inact.mgr",
        password_hash=pw_hash,
        phone="+94770000803",
        roles=[StaffRole.MANAGER],
        is_active=False,
    )
    tech1 = user_repo.create(
        full_name="Kasun Tech",
        email="tech1.ret@silverline.example.com",
        username="tech1.ret",
        password_hash=pw_hash,
        phone="+94770000804",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    tech2 = user_repo.create(
        full_name="Ruwan Tech",
        email="tech2.ret@silverline.example.com",
        username="tech2.ret",
        password_hash=pw_hash,
        phone="+94770000805",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    desk = user_repo.create(
        full_name="Nimali Desk",
        email="desk.ret@silverline.example.com",
        username="desk.ret",
        password_hash=pw_hash,
        phone="+94770000806",
        roles=[StaffRole.FRONT_DESK],
        is_active=True,
    )
    leave_tech = user_repo.create(
        full_name="Leave Tech",
        email="leave.ret@silverline.example.com",
        username="leave.ret",
        password_hash=pw_hash,
        phone="+94770000807",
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
                    "employee_code": "TECH-801",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": tech2_id,
                    "user_id": tech2.user_id,
                    "employee_code": "TECH-802",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": leave_tech_id,
                    "user_id": leave_tech.user_id,
                    "employee_code": "TECH-803",
                    "employment_status": "ON_LEAVE",
                },
            ]
        )
    )

    cust_id = uuid.uuid4()
    db_session.execute(
        insert(customer).values(
            customer_id=cust_id,
            customer_code="CUST-8001",
            full_name="Dinesh Silva",
            phone_primary="+94775556677",
        )
    )
    sr_id = uuid.uuid4()
    db_session.execute(
        insert(service_request).values(
            request_id=sr_id,
            request_number="SR-2026-8001",
            customer_id=cust_id,
            created_by_user_id=desk.user_id,
            service_category="MOBILE_REPAIR",
            request_channel="WALK_IN",
            reported_issue="Screen and battery replacement",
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
                    "job_number": "JOB-2026-8001",
                    "request_id": sr_id,
                    "created_by_user_id": manager1.user_id,
                    "job_type": "MOBILE_REPAIR",
                    "service_mode": "IN_STORE",
                    "priority": "HIGH",
                    "current_status": "IN_PROGRESS",
                    "received_at": now,
                },
                {
                    "job_id": job2_id,
                    "job_number": "JOB-2026-8002",
                    "request_id": sr_id,
                    "created_by_user_id": manager1.user_id,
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
                    "assigned_by_user_id": manager1.user_id,
                    "assignment_role": "PRIMARY",
                    "assignment_status": "ACTIVE",
                    "assigned_at": now,
                },
                {
                    "assignment_id": uuid.uuid4(),
                    "job_id": job2_id,
                    "technician_id": tech2_id,
                    "assigned_by_user_id": manager1.user_id,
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
        sku="SCR-801",
        part_name="OLED Screen Assembly",
        unit_of_measure="PCS",
        reorder_level=Decimal("3.000"),
    )
    part_b = part_repo.create(
        sku="CBL-802",
        part_name="Coaxial Cable",
        unit_of_measure="MTR",
        reorder_level=Decimal("10.000"),
    )

    loc_repo = SqlAlchemyStockLocationRepository(db_session)
    bal_repo = SqlAlchemyStockBalanceRepository(db_session)
    shop = loc_repo.create(location_name="Common Shop Store")
    bal_repo.record_opening_stock(
        part_id=part_a.part_id,
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("20.000"),
        performed_by_user_id=manager1.user_id,
        reference_note="Opening screen stock",
    )
    bal_repo.record_opening_stock(
        part_id=part_b.part_id,
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("50.000"),
        performed_by_user_id=manager1.user_id,
        reference_note="Opening cable stock",
    )

    return {
        "manager1": manager1,
        "manager2": manager2,
        "inactive_mgr": inactive_mgr,
        "tech1": tech1,
        "tech2": tech2,
        "desk": desk,
        "leave_tech": leave_tech,
        "tech1_id": tech1_id,
        "tech2_id": tech2_id,
        "job1_id": job1_id,
        "job2_id": job2_id,
        "part_a": part_a,
        "part_b": part_b,
        "shop": shop,
    }


def _issue_for_tech(
    db_session: Session,
    env: dict[str, object],
    *,
    tech_key: str = "tech1",
    job_key: str = "job1_id",
    qty_a: Decimal = Decimal("6.000"),
    qty_b: Decimal | None = None,
) -> PartIssueRecord:
    req_service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    req_items = [
        PartRequestItemDraft(
            part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
            requested_quantity=qty_a,
        )
    ]
    if qty_b is not None:
        req_items.append(
            PartRequestItemDraft(
                part_id=env["part_b"].part_id,  # type: ignore[attr-defined]
                requested_quantity=qty_b,
            )
        )
    created_req = req_service.create_part_request(
        actor=env[tech_key],  # type: ignore[arg-type]
        job_id=env[job_key],  # type: ignore[arg-type]
        items=req_items,
    )
    approved = req_service.review_part_request(
        actor=env["manager1"],  # type: ignore[arg-type]
        part_request_id=created_req.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=item.request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=item.requested_quantity,
            )
            for item in created_req.items
        ],
    )
    issue_service = PartIssueService(SqlAlchemyPartIssueRepository(db_session))
    return issue_service.issue_parts(
        actor=env["manager1"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
        items=[
            PartIssueItemDraft(
                request_item_id=item.request_item_id,
                issued_quantity=item.approved_quantity,
            )
            for item in approved.items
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


def test_mixed_good_damaged_defective_return_condition_policy_and_movements(
    db_session: Session,
) -> None:
    """GOOD restocks SHOP (+RETURN); DAMAGED & DEFECTIVE do NOT restock SHOP (+DAMAGE)."""
    env = _seed_return_env(db_session)
    issued = _issue_for_tech(db_session, env, qty_a=Decimal("6.000"))
    issue_item_id = issued.items[0].issue_item_id
    part_a_id = env["part_a"].part_id  # type: ignore[attr-defined]
    shop_id = env["shop"].stock_location_id  # type: ignore[attr-defined]

    # Opening 20.000 - issued 6.000 = 14.000 at SHOP
    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("14.000")

    # Technician consumes 1.000 first -> outstanding = 5.000
    cons_svc = PartConsumptionService(SqlAlchemyPartConsumptionRepository(db_session))
    cons_svc.record_consumption(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
        consumed_quantity=Decimal("1.000"),
    )
    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("14.000")

    # Return 2.000 GOOD + 1.500 DAMAGED + 0.500 DEFECTIVE (4.000 total of 5.000 outstanding)
    ret_svc = PartReturnService(
        SqlAlchemyPartReturnRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )
    created = ret_svc.record_return(
        actor=env["tech1"],  # type: ignore[arg-type]
        part_issue_id=issued.part_issue_id,
        received_by_user_id=env["manager2"].user_id,  # type: ignore[attr-defined]
        items=[
            PartReturnItemDraft(
                issue_item_id=issue_item_id,
                returned_quantity=Decimal("2.000"),
                item_condition=PartReturnItemCondition.GOOD,
                notes="Unopened boxes",
            ),
            PartReturnItemDraft(
                issue_item_id=issue_item_id,
                returned_quantity=Decimal("1.500"),
                item_condition=PartReturnItemCondition.DAMAGED,
                notes="Cracked bezel during install",
            ),
            PartReturnItemDraft(
                issue_item_id=issue_item_id,
                returned_quantity=Decimal("0.500"),
                item_condition=PartReturnItemCondition.DEFECTIVE,
                notes="Dead backlight out of box",
            ),
        ],
        notes="End-of-day return",
        reference_code="RET-01",
        client_ip="10.0.0.61",
    )

    assert created.returned_by_technician_id == env["tech1_id"]
    assert created.received_by_user_id == env["manager2"].user_id  # type: ignore[attr-defined]
    assert created.received_by_user_name == "Saman Manager"
    assert created.returned_at.tzinfo == UTC
    assert created.notes == "[REF:RET-01] End-of-day return"
    assert len(created.items) == 3

    by_cond = {item.item_condition: item for item in created.items}
    assert by_cond[PartReturnItemCondition.GOOD].restocked_to_shop is True
    assert by_cond[PartReturnItemCondition.GOOD].movement_type == StockMovementType.RETURN
    assert by_cond[PartReturnItemCondition.GOOD].shop_balance_after == Decimal("16.000")
    assert by_cond[PartReturnItemCondition.GOOD].outstanding_quantity == Decimal("1.000")

    for bad_cond in (PartReturnItemCondition.DAMAGED, PartReturnItemCondition.DEFECTIVE):
        assert by_cond[bad_cond].restocked_to_shop is False
        assert by_cond[bad_cond].movement_type == StockMovementType.DAMAGE
        assert by_cond[bad_cond].shop_balance_after is None
        assert by_cond[bad_cond].outstanding_quantity == Decimal("1.000")

    # POLICY CHECK: SHOP balance increased ONLY by 2.000 GOOD (14 -> 16), not DAMAGED/DEFECTIVE
    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("16.000")

    # Verify stock_movement directions and foreign keys
    ret_mvs = (
        db_session.execute(select(stock_movement).where(stock_movement.c.movement_type == "RETURN"))
        .mappings()
        .all()
    )
    assert len(ret_mvs) == 1
    assert ret_mvs[0]["from_location_id"] is None
    assert ret_mvs[0]["to_location_id"] == shop_id
    assert Decimal(ret_mvs[0]["quantity"]) == Decimal("2.000")
    assert ret_mvs[0]["return_item_id"] == by_cond[PartReturnItemCondition.GOOD].return_item_id

    dmg_mvs = (
        db_session.execute(select(stock_movement).where(stock_movement.c.movement_type == "DAMAGE"))
        .mappings()
        .all()
    )
    assert len(dmg_mvs) == 2
    for mv in dmg_mvs:
        assert mv["from_location_id"] == shop_id
        assert mv["to_location_id"] is None
        assert mv["return_item_id"] is not None

    # Verify returnable summary & M6-06 outstanding both agree on 1.000 remaining
    summary = ret_svc.get_issue_returnable_summary(
        actor=env["tech1"],  # type: ignore[arg-type]
        part_issue_id=issued.part_issue_id,
    )
    assert summary.is_eligible_for_return is True
    assert summary.return_count == 1
    assert summary.items[0].returned_good_quantity == Decimal("2.000")
    assert summary.items[0].returned_damaged_quantity == Decimal("1.500")
    assert summary.items[0].returned_defective_quantity == Decimal("0.500")
    assert summary.items[0].total_returned_quantity == Decimal("4.000")
    assert summary.items[0].outstanding_quantity == Decimal("1.000")

    m606_out = cons_svc.get_issue_item_outstanding(
        actor=env["tech1"],  # type: ignore[arg-type]
        issue_item_id=issue_item_id,
    )
    assert m606_out.outstanding_quantity == Decimal("1.000")

    # Duplicate reference_code rejected with 409
    with pytest.raises(ConflictError) as exc_dup:
        ret_svc.record_return(
            actor=env["tech1"],  # type: ignore[arg-type]
            part_issue_id=issued.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=issue_item_id,
                    returned_quantity=Decimal("1.000"),
                    item_condition=PartReturnItemCondition.GOOD,
                )
            ],
            reference_code="ret-01",
        )
    assert exc_dup.value.code == "DUPLICATE_PART_RETURN"

    # Over-return (1.001 > 1.000) rejected with 422
    with pytest.raises(BusinessRuleError) as exc_over:
        ret_svc.record_return(
            actor=env["tech1"],  # type: ignore[arg-type]
            part_issue_id=issued.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=issue_item_id,
                    returned_quantity=Decimal("1.001"),
                    item_condition=PartReturnItemCondition.GOOD,
                )
            ],
        )
    assert exc_over.value.code == "RETURNED_QUANTITY_EXCEEDS_OUTSTANDING"

    # Return final 1.000 omitting received_by_user_id -> defaults to issuing Manager (manager1)
    final_ret = ret_svc.record_return(
        actor=env["tech1"],  # type: ignore[arg-type]
        part_issue_id=issued.part_issue_id,
        items=[
            PartReturnItemDraft(
                issue_item_id=issue_item_id,
                returned_quantity=Decimal("1.000"),
                item_condition=PartReturnItemCondition.GOOD,
            )
        ],
    )
    assert final_ret.received_by_user_id == env["manager1"].user_id  # type: ignore[attr-defined]
    assert final_ret.items[0].outstanding_quantity == Decimal("0.000")
    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("17.000")

    # Returning after 0 outstanding -> 409 NO_OUTSTANDING_QUANTITY
    with pytest.raises(ConflictError) as exc_zero:
        ret_svc.record_return(
            actor=env["tech1"],  # type: ignore[arg-type]
            part_issue_id=issued.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=issue_item_id,
                    returned_quantity=Decimal("0.001"),
                    item_condition=PartReturnItemCondition.GOOD,
                )
            ],
        )
    assert exc_zero.value.code == "NO_OUTSTANDING_QUANTITY"

    # Verify PART_RETURNED audit rows
    audit_count = db_session.execute(
        select(func.count()).select_from(AuditLog).where(AuditLog.action_type == "PART_RETURNED")
    ).scalar_one()
    assert audit_count == 2


def test_authorization_receiver_job_statuses_and_quantity_validations(db_session: Session) -> None:
    env = _seed_return_env(db_session)
    issued1 = _issue_for_tech(
        db_session, env, tech_key="tech1", job_key="job1_id", qty_a=Decimal("5.000")
    )
    issued2 = _issue_for_tech(
        db_session, env, tech_key="tech2", job_key="job2_id", qty_a=Decimal("5.000")
    )
    line1 = issued1.items[0].issue_item_id
    line2 = issued2.items[0].issue_item_id
    svc = PartReturnService(SqlAlchemyPartReturnRepository(db_session))

    valid_item = [
        PartReturnItemDraft(
            issue_item_id=line1,
            returned_quantity=Decimal("1.000"),
            item_condition=PartReturnItemCondition.GOOD,
        )
    ]

    # Manager-only & Front Desk cannot record returns
    for actor in (env["manager1"], env["desk"]):
        with pytest.raises(ForbiddenError) as exc_role:
            svc.record_return(
                actor=actor,  # type: ignore[arg-type]
                part_issue_id=issued1.part_issue_id,
                items=valid_item,
            )
        assert exc_role.value.code == "INSUFFICIENT_PERMISSIONS"

    # Inactive staff account rejected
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
        svc.record_return(actor=inactive_t1, part_issue_id=issued1.part_issue_id, items=valid_item)
    assert exc_inact.value.code == "ACCOUNT_INACTIVE"

    # ON_LEAVE technician rejected
    with pytest.raises(ForbiddenError) as exc_leave:
        svc.record_return(
            actor=env["leave_tech"],  # type: ignore[arg-type]
            part_issue_id=issued1.part_issue_id,
            items=valid_item,
        )
    assert exc_leave.value.code == "TECHNICIAN_NOT_ACTIVE"

    # Cross-technician return rejected
    with pytest.raises(ForbiddenError) as exc_cross:
        svc.record_return(
            actor=env["tech2"],  # type: ignore[arg-type]
            part_issue_id=issued1.part_issue_id,
            items=valid_item,
        )
    assert exc_cross.value.code == "PART_ISSUE_NOT_OWNED_BY_TECHNICIAN"

    # Receiving user validations: missing (404), non-manager (422), inactive manager (422)
    with pytest.raises(NotFoundError) as exc_no_recv:
        svc.record_return(
            actor=t1,
            part_issue_id=issued1.part_issue_id,
            received_by_user_id=uuid.uuid4(),
            items=valid_item,
        )
    assert exc_no_recv.value.code == "RECEIVING_USER_NOT_FOUND"

    for bad_recv in (env["desk"].user_id, env["tech2"].user_id, env["inactive_mgr"].user_id):  # type: ignore[attr-defined]
        with pytest.raises(BusinessRuleError) as exc_bad_recv:
            svc.record_return(
                actor=t1,
                part_issue_id=issued1.part_issue_id,
                received_by_user_id=bad_recv,
                items=valid_item,
            )
        assert exc_bad_recv.value.code == "INVALID_RECEIVING_USER"

    # Cross-issue issue_item_id rejected
    with pytest.raises(BusinessRuleError) as exc_bad_line:
        svc.record_return(
            actor=t1,
            part_issue_id=issued1.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=line2,
                    returned_quantity=Decimal("1.000"),
                    item_condition=PartReturnItemCondition.GOOD,
                )
            ],
        )
    assert exc_bad_line.value.code == "INVALID_ISSUE_ITEM_ID"

    # Cumulative split across conditions exceeding outstanding rejected (3 GOOD + 3 DAMAGED > 5)
    with pytest.raises(BusinessRuleError) as exc_split_over:
        svc.record_return(
            actor=t1,
            part_issue_id=issued1.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=line1,
                    returned_quantity=Decimal("3.000"),
                    item_condition=PartReturnItemCondition.GOOD,
                ),
                PartReturnItemDraft(
                    issue_item_id=line1,
                    returned_quantity=Decimal("3.000"),
                    item_condition=PartReturnItemCondition.DAMAGED,
                ),
            ],
        )
    assert exc_split_over.value.code == "RETURNED_QUANTITY_EXCEEDS_OUTSTANDING"

    # Invalid quantities rejected
    for bad_qty in (
        Decimal("0"),
        Decimal("-1"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("1.1234"),
    ):
        with pytest.raises(BusinessRuleError) as exc_qty:
            svc.record_return(
                actor=t1,
                part_issue_id=issued1.part_issue_id,
                items=[
                    PartReturnItemDraft(
                        issue_item_id=line1,
                        returned_quantity=bad_qty,
                        item_condition=PartReturnItemCondition.GOOD,
                    )
                ],
            )
        assert exc_qty.value.code == "INVALID_RETURNED_QUANTITY"

    # Job status: COMPLETED and CANCELLED ARE allowed for returns (reconciliation before closure!)
    for allowed_status in ("COMPLETED", "CANCELLED"):
        db_session.execute(
            update(service_job)
            .where(service_job.c.job_id == env["job1_id"])
            .values(current_status=allowed_status)
        )
        db_session.commit()
        r = svc.record_return(
            actor=t1,
            part_issue_id=issued1.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=line1,
                    returned_quantity=Decimal("1.000"),
                    item_condition=PartReturnItemCondition.GOOD,
                )
            ],
        )
        assert r.job_status == allowed_status

    # Job status: CLOSED is rejected
    db_session.execute(
        update(service_job)
        .where(service_job.c.job_id == env["job1_id"])
        .values(current_status="CLOSED")
    )
    db_session.commit()
    with pytest.raises(BusinessRuleError) as exc_closed:
        svc.record_return(actor=t1, part_issue_id=issued1.part_issue_id, items=valid_item)
    assert exc_closed.value.code == "JOB_NOT_ELIGIBLE_FOR_RETURN"


def test_atomic_rollback_and_role_scoped_views(db_session: Session) -> None:
    env = _seed_return_env(db_session)
    issued1 = _issue_for_tech(
        db_session, env, tech_key="tech1", job_key="job1_id", qty_a=Decimal("5.000")
    )
    issued2 = _issue_for_tech(
        db_session, env, tech_key="tech2", job_key="job2_id", qty_a=Decimal("5.000")
    )
    part_a_id = env["part_a"].part_id  # type: ignore[attr-defined]
    shop_id = env["shop"].stock_location_id  # type: ignore[attr-defined]

    # Balance after issuing 5 + 5 from 20 opening = 10.000
    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("10.000")

    repo = SqlAlchemyPartReturnRepository(db_session)
    svc = PartReturnService(repo)

    # 1. Mid-tx crash rolls back part_return, part_return_item, stock_balance, stock_movement
    def _crash(_record) -> None:
        raise RuntimeError("Simulated return audit crash")

    with pytest.raises(RuntimeError, match="Simulated return audit crash"):
        repo.create(
            technician_user_id=env["tech1"].user_id,  # type: ignore[attr-defined]
            part_issue_id=issued1.part_issue_id,
            items=[
                PartReturnItemDraft(
                    issue_item_id=issued1.items[0].issue_item_id,
                    returned_quantity=Decimal("2.000"),
                    item_condition=PartReturnItemCondition.GOOD,
                )
            ],
            audit_callback=_crash,
        )

    assert _shop_balance(db_session, part_a_id, shop_id) == Decimal("10.000")
    assert db_session.execute(select(func.count()).select_from(part_return)).scalar_one() == 0
    assert db_session.execute(select(func.count()).select_from(part_return_item)).scalar_one() == 0
    assert (
        db_session.execute(
            select(func.count())
            .select_from(stock_movement)
            .where(stock_movement.c.movement_type.in_(["RETURN", "DAMAGE"]))
        ).scalar_one()
        == 0
    )

    # 2. Record one return per technician and verify role-scoped views & IDOR protection
    r1 = svc.record_return(
        actor=env["tech1"],  # type: ignore[arg-type]
        part_issue_id=issued1.part_issue_id,
        items=[
            PartReturnItemDraft(
                issue_item_id=issued1.items[0].issue_item_id,
                returned_quantity=Decimal("2.000"),
                item_condition=PartReturnItemCondition.GOOD,
            )
        ],
    )
    r2 = svc.record_return(
        actor=env["tech2"],  # type: ignore[arg-type]
        part_issue_id=issued2.part_issue_id,
        items=[
            PartReturnItemDraft(
                issue_item_id=issued2.items[0].issue_item_id,
                returned_quantity=Decimal("1.000"),
                item_condition=PartReturnItemCondition.DAMAGED,
            )
        ],
    )

    # Manager sees both
    mgr_rows, mgr_total = svc.list_returns(actor=env["manager1"])  # type: ignore[arg-type]
    assert mgr_total == 2
    assert {r.part_return_id for r in mgr_rows} == {r1.part_return_id, r2.part_return_id}

    # Tech1 sees only r1, gets 404 on r2 (IDOR), and 403 when filtering by tech2_id
    t1_rows, t1_total = svc.list_returns(actor=env["tech1"])  # type: ignore[arg-type]
    assert t1_total == 1
    assert t1_rows[0].part_return_id == r1.part_return_id

    with pytest.raises(NotFoundError) as exc_idor:
        svc.get_return(actor=env["tech1"], part_return_id=r2.part_return_id)  # type: ignore[arg-type]
    assert exc_idor.value.code == "PART_RETURN_NOT_FOUND"

    with pytest.raises(ForbiddenError) as exc_probe:
        svc.list_returns(actor=env["tech1"], technician_id=env["tech2_id"])  # type: ignore[arg-type]
    assert exc_probe.value.code == "CROSS_TECHNICIAN_ACCESS_FORBIDDEN"
