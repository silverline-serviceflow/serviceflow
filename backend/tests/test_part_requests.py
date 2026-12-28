"""Unit, repository, and service tests for M6-03 parts request creation & retrieval."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, func, insert, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import hash_password
from app.db.base import Base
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
from app.repositories.part_requests import (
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
from app.schemas.part_requests import PartRequestItemStatus, PartRequestStatus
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


def _seed_base_entities(db_session: Session) -> dict[str, object]:
    """Seed roles, staff users, technicians, parts, customer, service request, and jobs."""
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
        phone="+94770000010",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    tech1_user = user_repo.create(
        full_name="Kasun Tech",
        email="tech1@silverline.example.com",
        username="tech1.user",
        password_hash=pw_hash,
        phone="+94770000011",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    tech2_user = user_repo.create(
        full_name="Ruwan Tech",
        email="tech2@silverline.example.com",
        username="tech2.user",
        password_hash=pw_hash,
        phone="+94770000012",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    desk_user = user_repo.create(
        full_name="Nimali Desk",
        email="desk@silverline.example.com",
        username="desk.user",
        password_hash=pw_hash,
        phone="+94770000013",
        roles=[StaffRole.FRONT_DESK],
        is_active=True,
    )
    tech_no_profile = user_repo.create(
        full_name="Unlinked Tech",
        email="noprof@silverline.example.com",
        username="noprof.tech",
        password_hash=pw_hash,
        phone="+94770000014",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    inactive_emp_user = user_repo.create(
        full_name="OnLeave Tech",
        email="leave@silverline.example.com",
        username="leave.tech",
        password_hash=pw_hash,
        phone="+94770000015",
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
                    "user_id": tech1_user.user_id,
                    "employee_code": "TECH-001",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": tech2_id,
                    "user_id": tech2_user.user_id,
                    "employee_code": "TECH-002",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": leave_tech_id,
                    "user_id": inactive_emp_user.user_id,
                    "employee_code": "TECH-003",
                    "employment_status": "ON_LEAVE",
                },
            ]
        )
    )

    customer_id = uuid.uuid4()
    db_session.execute(
        insert(customer).values(
            customer_id=customer_id,
            customer_code="CUST-0001",
            full_name="Saman Perera",
            phone_primary="+94771112233",
        )
    )
    sr_id = uuid.uuid4()
    db_session.execute(
        insert(service_request).values(
            request_id=sr_id,
            request_number="SR-2026-0001",
            customer_id=customer_id,
            created_by_user_id=desk_user.user_id,
            service_category="MOBILE_REPAIR",
            request_channel="WALK_IN",
            reported_issue="Cracked display",
            request_status="CONVERTED",
        )
    )
    db_session.commit()

    part_repo = SqlAlchemyPartRepository(db_session)
    part_a = part_repo.create(
        sku="LCD-A10",
        part_name="OLED Screen Assembly",
        unit_of_measure="PCS",
        reorder_level=Decimal("5.000"),
    )
    part_b = part_repo.create(
        sku="BAT-B20",
        part_name="Replacement Battery",
        unit_of_measure="PCS",
        reorder_level=Decimal("10.000"),
    )
    part_inactive = part_repo.create(
        sku="OLD-C30",
        part_name="Discontinued Cable",
        unit_of_measure="PCS",
        reorder_level=Decimal("1.000"),
    )
    part_repo.update(part_inactive.part_id, {"is_active": False})

    return {
        "manager": manager,
        "tech1_user": tech1_user,
        "tech2_user": tech2_user,
        "desk_user": desk_user,
        "tech_no_profile": tech_no_profile,
        "inactive_emp_user": inactive_emp_user,
        "tech1_id": tech1_id,
        "tech2_id": tech2_id,
        "leave_tech_id": leave_tech_id,
        "service_request_id": sr_id,
        "part_a": part_a,
        "part_b": part_b,
        "part_inactive": part_inactive,
    }


def _create_job_with_assignment(
    db_session: Session,
    *,
    service_request_id: uuid.UUID,
    created_by_user_id: uuid.UUID,
    job_number: str,
    job_status: str = "IN_PROGRESS",
    assigned_tech_id: uuid.UUID | None = None,
    assignment_status: str = "ACTIVE",
    assignment_role: str = "PRIMARY",
) -> uuid.UUID:
    job_id = uuid.uuid4()
    db_session.execute(
        insert(service_job).values(
            job_id=job_id,
            job_number=job_number,
            request_id=service_request_id,
            created_by_user_id=created_by_user_id,
            job_type="MOBILE_REPAIR",
            service_mode="IN_STORE",
            priority="NORMAL",
            current_status=job_status,
            received_at=datetime.now(UTC),
        )
    )
    if assigned_tech_id is not None:
        db_session.execute(
            insert(technician_assignment).values(
                assignment_id=uuid.uuid4(),
                job_id=job_id,
                technician_id=assigned_tech_id,
                assigned_by_user_id=created_by_user_id,
                assignment_role=assignment_role,
                assignment_status=assignment_status,
                assigned_at=datetime.now(UTC),
            )
        )
    db_session.commit()
    return job_id


def test_create_part_request_single_and_multiple_parts_with_audit(db_session: Session) -> None:
    env = _seed_base_entities(db_session)
    service = PartRequestService(
        SqlAlchemyPartRequestRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )
    job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-2026-0001",
        job_status="IN_PROGRESS",
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
    )

    created = service.create_part_request(
        actor=env["tech1_user"],  # type: ignore[arg-type]
        job_id=job_id,
        items=[
            PartRequestItemDraft(
                part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                requested_quantity=Decimal("1.5"),
                notes="  Needs replacement screen  ",
            ),
            PartRequestItemDraft(
                part_id=env["part_b"].part_id,  # type: ignore[attr-defined]
                requested_quantity=Decimal("2"),
                notes=None,
            ),
        ],
        client_ip="127.0.0.1",
    )

    assert created.job_id == job_id
    assert created.job_number == "JOB-2026-0001"
    assert created.job_type == "MOBILE_REPAIR"
    assert created.job_status == "IN_PROGRESS"
    assert created.requested_by_technician_id == env["tech1_id"]
    assert created.request_status == PartRequestStatus.PENDING
    assert created.reviewed_by_user_id is None
    assert created.reviewed_at is None
    assert created.review_note is None
    assert len(created.items) == 2

    # Deterministic SKU order: BAT-B20 then LCD-A10
    assert created.items[0].sku == "BAT-B20"
    assert created.items[0].requested_quantity == Decimal("2.000")
    assert created.items[0].approved_quantity == Decimal("0.000")
    assert created.items[0].item_status == PartRequestItemStatus.PENDING
    assert created.items[1].sku == "LCD-A10"
    assert created.items[1].requested_quantity == Decimal("1.500")
    assert created.items[1].notes == "Needs replacement screen"

    audit_count = db_session.execute(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.action_type == "PART_REQUEST_CREATED",
            AuditLog.entity_id == created.part_request_id,
        )
    ).scalar_one()
    assert audit_count == 1


@pytest.mark.parametrize("job_status", ["ASSIGNED", "IN_PROGRESS", "ON_HOLD"])
def test_eligible_job_statuses_and_assistant_assignment_succeed(
    db_session: Session,
    job_status: str,
) -> None:
    env = _seed_base_entities(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number=f"JOB-{job_status}",
        job_status=job_status,
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
        assignment_role="ASSISTANT",
    )

    created = service.create_part_request(
        actor=env["tech1_user"],  # type: ignore[arg-type]
        job_id=job_id,
        items=[
            PartRequestItemDraft(
                part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                requested_quantity=Decimal("1"),
            )
        ],
    )
    assert created.job_status == job_status
    assert created.request_status == PartRequestStatus.PENDING


@pytest.mark.parametrize(
    "ineligible_status",
    ["CREATED", "AWAITING_CUSTOMER_APPROVAL", "APPROVED", "COMPLETED", "CANCELLED", "CLOSED"],
)
def test_ineligible_job_statuses_rejected(
    db_session: Session,
    ineligible_status: str,
) -> None:
    env = _seed_base_entities(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number=f"JOB-{ineligible_status}",
        job_status=ineligible_status,
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
    )

    with pytest.raises(BusinessRuleError) as exc_info:
        service.create_part_request(
            actor=env["tech1_user"],  # type: ignore[arg-type]
            job_id=job_id,
            items=[
                PartRequestItemDraft(
                    part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                    requested_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_info.value.code == "JOB_NOT_ELIGIBLE_FOR_PART_REQUEST"


def test_assignment_checked_before_job_status_and_inactive_assignments_rejected(
    db_session: Session,
) -> None:
    env = _seed_base_entities(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))

    # Job assigned to tech2 AND in COMPLETED status: tech1 must receive 403, not 422
    other_job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-TECH2-DONE",
        job_status="COMPLETED",
        assigned_tech_id=env["tech2_id"],  # type: ignore[arg-type]
    )
    with pytest.raises(ForbiddenError) as exc_info:
        service.create_part_request(
            actor=env["tech1_user"],  # type: ignore[arg-type]
            job_id=other_job_id,
            items=[
                PartRequestItemDraft(
                    part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                    requested_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_info.value.code == "JOB_NOT_ASSIGNED_TO_TECHNICIAN"

    # Cancelled assignment for tech1 must also be rejected
    cancelled_assign_job = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-CANCELLED-ASSIGN",
        job_status="IN_PROGRESS",
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
        assignment_status="CANCELLED",
    )
    with pytest.raises(ForbiddenError) as exc_info2:
        service.create_part_request(
            actor=env["tech1_user"],  # type: ignore[arg-type]
            job_id=cancelled_assign_job,
            items=[
                PartRequestItemDraft(
                    part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                    requested_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_info2.value.code == "JOB_NOT_ASSIGNED_TO_TECHNICIAN"


def test_service_layer_authorization_and_profile_guards(db_session: Session) -> None:
    env = _seed_base_entities(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-AUTH-CHECK",
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
    )
    sample_item = [
        PartRequestItemDraft(
            part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
            requested_quantity=Decimal("1"),
        )
    ]

    # Manager-only and Front Desk rejected at service layer
    for non_tech in (env["manager"], env["desk_user"]):
        with pytest.raises(ForbiddenError) as exc_info:
            service.create_part_request(
                actor=non_tech,  # type: ignore[arg-type]
                job_id=job_id,
                items=sample_item,
            )
        assert exc_info.value.code == "INSUFFICIENT_PERMISSIONS"

    # Inactive staff user rejected
    tech1: StaffUserRecord = env["tech1_user"]  # type: ignore[assignment]
    inactive_actor = StaffUserRecord(
        user_id=tech1.user_id,
        full_name=tech1.full_name,
        email=tech1.email,
        username=tech1.username,
        password_hash=tech1.password_hash,
        phone=tech1.phone,
        is_active=False,
        roles=tech1.roles,
        created_at=tech1.created_at,
        last_login_at=tech1.last_login_at,
    )
    with pytest.raises(ForbiddenError) as exc_inactive:
        service.create_part_request(actor=inactive_actor, job_id=job_id, items=sample_item)
    assert exc_inactive.value.code == "ACCOUNT_INACTIVE"

    # Technician without technician table row rejected
    with pytest.raises(ForbiddenError) as exc_no_profile:
        service.create_part_request(
            actor=env["tech_no_profile"],  # type: ignore[arg-type]
            job_id=job_id,
            items=sample_item,
        )
    assert exc_no_profile.value.code == "TECHNICIAN_PROFILE_REQUIRED"

    # Technician with ON_LEAVE employment status rejected
    with pytest.raises(ForbiddenError) as exc_leave:
        service.create_part_request(
            actor=env["inactive_emp_user"],  # type: ignore[arg-type]
            job_id=job_id,
            items=sample_item,
        )
    assert exc_leave.value.code == "TECHNICIAN_NOT_ACTIVE"


def test_service_layer_quantity_duplicate_and_notes_validation(db_session: Session) -> None:
    env = _seed_base_entities(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-VAL-CHECK",
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
    )
    part_id = env["part_a"].part_id  # type: ignore[attr-defined]
    tech1 = env["tech1_user"]

    # Empty items
    with pytest.raises(BusinessRuleError) as exc_empty:
        service.create_part_request(actor=tech1, job_id=job_id, items=[])  # type: ignore[arg-type]
    assert exc_empty.value.code == "EMPTY_PART_REQUEST_ITEMS"

    # Duplicate part_id
    with pytest.raises(BusinessRuleError) as exc_dup:
        service.create_part_request(
            actor=tech1,  # type: ignore[arg-type]
            job_id=job_id,
            items=[
                PartRequestItemDraft(part_id=part_id, requested_quantity=Decimal("1")),
                PartRequestItemDraft(part_id=part_id, requested_quantity=Decimal("2")),
            ],
        )
    assert exc_dup.value.code == "DUPLICATE_PART_IN_REQUEST"

    # Zero, negative, NaN, Infinity, >3 decimal places, overflow
    invalid_quantities = [
        Decimal("0"),
        Decimal("0.000"),
        Decimal("-1"),
        Decimal("-0.001"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("1.2345"),
        Decimal("1000000000.000"),
    ]
    for bad_qty in invalid_quantities:
        with pytest.raises(BusinessRuleError) as exc_qty:
            service.create_part_request(
                actor=tech1,  # type: ignore[arg-type]
                job_id=job_id,
                items=[PartRequestItemDraft(part_id=part_id, requested_quantity=bad_qty)],
            )
        assert exc_qty.value.code == "INVALID_REQUESTED_QUANTITY"

    # Control character in notes
    with pytest.raises(BusinessRuleError) as exc_notes:
        service.create_part_request(
            actor=tech1,  # type: ignore[arg-type]
            job_id=job_id,
            items=[
                PartRequestItemDraft(
                    part_id=part_id,
                    requested_quantity=Decimal("1"),
                    notes="Bad\x00note",
                )
            ],
        )
    assert exc_notes.value.code == "INVALID_ITEM_NOTES"


def test_transaction_rollback_leaves_no_orphan_header_or_items(db_session: Session) -> None:
    env = _seed_base_entities(db_session)
    repo = SqlAlchemyPartRequestRepository(db_session)
    job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-ROLLBACK",
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
    )

    # 1. Second item references inactive part -> fails with zero persisted records
    with pytest.raises(BusinessRuleError) as exc_inactive:
        repo.create(
            technician_user_id=env["tech1_user"].user_id,  # type: ignore[attr-defined]
            job_id=job_id,
            items=[
                PartRequestItemDraft(
                    part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                    requested_quantity=Decimal("1"),
                ),
                PartRequestItemDraft(
                    part_id=env["part_inactive"].part_id,  # type: ignore[attr-defined]
                    requested_quantity=Decimal("2"),
                ),
            ],
        )
    assert exc_inactive.value.code == "INACTIVE_PART"

    # 2. Simulated persistence failure in audit callback AFTER header + items inserted
    def _failing_audit(_record) -> None:
        raise RuntimeError("Simulated audit persistence crash")

    with pytest.raises(RuntimeError, match="Simulated audit persistence crash"):
        repo.create(
            technician_user_id=env["tech1_user"].user_id,  # type: ignore[attr-defined]
            job_id=job_id,
            items=[
                PartRequestItemDraft(
                    part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                    requested_quantity=Decimal("1"),
                ),
                PartRequestItemDraft(
                    part_id=env["part_b"].part_id,  # type: ignore[attr-defined]
                    requested_quantity=Decimal("2"),
                ),
            ],
            audit_callback=_failing_audit,
        )

    assert db_session.execute(select(func.count()).select_from(part_request)).scalar_one() == 0
    assert db_session.execute(select(func.count()).select_from(part_request_item)).scalar_one() == 0
    assert db_session.execute(select(func.count()).select_from(AuditLog)).scalar_one() == 0


def test_creating_part_request_does_not_modify_stock_balances_or_movements(
    db_session: Session,
) -> None:
    env = _seed_base_entities(db_session)
    loc_repo = SqlAlchemyStockLocationRepository(db_session)
    bal_repo = SqlAlchemyStockBalanceRepository(db_session)
    shop = loc_repo.create(location_name="Main Shop Store")
    bal_repo.record_opening_stock(
        part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("20.000"),
        performed_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        reference_note="Opening count",
    )

    movements_before = db_session.execute(
        select(func.count()).select_from(stock_movement)
    ).scalar_one()

    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    job_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-NO-STOCK-MUT",
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
    )
    service.create_part_request(
        actor=env["tech1_user"],  # type: ignore[arg-type]
        job_id=job_id,
        items=[
            PartRequestItemDraft(
                part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                requested_quantity=Decimal("15.000"),
            )
        ],
    )

    qty_after = db_session.execute(
        select(stock_balance.c.quantity_on_hand).where(
            stock_balance.c.part_id == env["part_a"].part_id,  # type: ignore[attr-defined]
            stock_balance.c.stock_location_id == shop.stock_location_id,
        )
    ).scalar_one()
    movements_after = db_session.execute(
        select(func.count()).select_from(stock_movement)
    ).scalar_one()

    assert Decimal(qty_after) == Decimal("20.000")
    assert movements_after == movements_before


def test_ownership_scoped_list_and_detail_prevents_cross_technician_access(
    db_session: Session,
) -> None:
    env = _seed_base_entities(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))

    job1_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-TECH1",
        assigned_tech_id=env["tech1_id"],  # type: ignore[arg-type]
    )
    job2_id = _create_job_with_assignment(
        db_session,
        service_request_id=env["service_request_id"],  # type: ignore[arg-type]
        created_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        job_number="JOB-TECH2",
        assigned_tech_id=env["tech2_id"],  # type: ignore[arg-type]
    )

    req1 = service.create_part_request(
        actor=env["tech1_user"],  # type: ignore[arg-type]
        job_id=job1_id,
        items=[
            PartRequestItemDraft(
                part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                requested_quantity=Decimal("1"),
            )
        ],
    )
    req2 = service.create_part_request(
        actor=env["tech2_user"],  # type: ignore[arg-type]
        job_id=job2_id,
        items=[
            PartRequestItemDraft(
                part_id=env["part_b"].part_id,  # type: ignore[attr-defined]
                requested_quantity=Decimal("3"),
            )
        ],
    )

    tech1_list, tech1_total = service.list_own_part_requests(actor=env["tech1_user"])  # type: ignore[arg-type]
    assert tech1_total == 1
    assert [r.part_request_id for r in tech1_list] == [req1.part_request_id]

    fetched = service.get_own_part_request(
        actor=env["tech1_user"],  # type: ignore[arg-type]
        part_request_id=req1.part_request_id,
    )
    assert fetched.part_request_id == req1.part_request_id

    # Cross-technician IDOR attempt raises 404 PART_REQUEST_NOT_FOUND
    with pytest.raises(NotFoundError) as exc_idor:
        service.get_own_part_request(
            actor=env["tech1_user"],  # type: ignore[arg-type]
            part_request_id=req2.part_request_id,
        )
    assert exc_idor.value.code == "PART_REQUEST_NOT_FOUND"
