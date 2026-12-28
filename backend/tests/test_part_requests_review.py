"""Unit, repository, service, and rollback tests for M6-04 Manager parts request review."""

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
    PartRequestItemDecisionDraft,
    PartRequestItemDraft,
    PartRequestRecord,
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
from app.schemas.part_requests import (
    PartRequestItemDecision,
    PartRequestItemStatus,
    PartRequestStatus,
)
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


def _seed_review_env(db_session: Session) -> dict[str, object]:
    """Seed users, roles, technician, assigned job, parts, and opening shop stock."""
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
        phone="+94770000101",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    manager2 = user_repo.create(
        full_name="Sunil Manager",
        email="mgr2@silverline.example.com",
        username="mgr2.user",
        password_hash=pw_hash,
        phone="+94770000102",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    tech_user = user_repo.create(
        full_name="Kasun Tech",
        email="tech@silverline.example.com",
        username="tech.user",
        password_hash=pw_hash,
        phone="+94770000103",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    desk_user = user_repo.create(
        full_name="Nimali Desk",
        email="desk@silverline.example.com",
        username="desk.user",
        password_hash=pw_hash,
        phone="+94770000104",
        roles=[StaffRole.FRONT_DESK],
        is_active=True,
    )
    dual_user = user_repo.create(
        full_name="Dinesh Dual",
        email="dual@silverline.example.com",
        username="dual.user",
        password_hash=pw_hash,
        phone="+94770000105",
        roles=[StaffRole.MANAGER, StaffRole.TECHNICIAN],
        is_active=True,
    )

    tech_id = uuid.uuid4()
    dual_tech_id = uuid.uuid4()
    db_session.execute(
        insert(technician).values(
            [
                {
                    "technician_id": tech_id,
                    "user_id": tech_user.user_id,
                    "employee_code": "TECH-201",
                    "employment_status": "ACTIVE",
                },
                {
                    "technician_id": dual_tech_id,
                    "user_id": dual_user.user_id,
                    "employee_code": "TECH-202",
                    "employment_status": "ACTIVE",
                },
            ]
        )
    )

    cust_id = uuid.uuid4()
    db_session.execute(
        insert(customer).values(
            customer_id=cust_id,
            customer_code="CUST-2001",
            full_name="Pradeep Silva",
            phone_primary="+94771234567",
        )
    )
    sr_id = uuid.uuid4()
    db_session.execute(
        insert(service_request).values(
            request_id=sr_id,
            request_number="SR-2026-2001",
            customer_id=cust_id,
            created_by_user_id=desk_user.user_id,
            service_category="MOBILE_REPAIR",
            request_channel="WALK_IN",
            reported_issue="Battery & screen replacement",
            request_status="CONVERTED",
        )
    )

    job_id = uuid.uuid4()
    dual_job_id = uuid.uuid4()
    now = datetime.now(UTC)
    db_session.execute(
        insert(service_job).values(
            [
                {
                    "job_id": job_id,
                    "job_number": "JOB-2026-2001",
                    "request_id": sr_id,
                    "created_by_user_id": manager.user_id,
                    "job_type": "MOBILE_REPAIR",
                    "service_mode": "IN_STORE",
                    "priority": "HIGH",
                    "current_status": "IN_PROGRESS",
                    "received_at": now,
                },
                {
                    "job_id": dual_job_id,
                    "job_number": "JOB-2026-2002",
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
                    "job_id": job_id,
                    "technician_id": tech_id,
                    "assigned_by_user_id": manager.user_id,
                    "assignment_role": "PRIMARY",
                    "assignment_status": "ACTIVE",
                    "assigned_at": now,
                },
                {
                    "assignment_id": uuid.uuid4(),
                    "job_id": dual_job_id,
                    "technician_id": dual_tech_id,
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
        sku="BAT-100",
        part_name="Battery Pack",
        unit_of_measure="PCS",
        reorder_level=Decimal("5.000"),
    )
    part_b = part_repo.create(
        sku="SCR-200",
        part_name="OLED Panel",
        unit_of_measure="PCS",
        reorder_level=Decimal("3.000"),
    )

    loc_repo = SqlAlchemyStockLocationRepository(db_session)
    bal_repo = SqlAlchemyStockBalanceRepository(db_session)
    shop = loc_repo.create(location_name="Common Shop Store")
    bal_repo.record_opening_stock(
        part_id=part_a.part_id,
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("30.000"),
        performed_by_user_id=manager.user_id,
        reference_note="Opening balance A",
    )
    bal_repo.record_opening_stock(
        part_id=part_b.part_id,
        stock_location_id=shop.stock_location_id,
        quantity=Decimal("15.000"),
        performed_by_user_id=manager.user_id,
        reference_note="Opening balance B",
    )

    return {
        "manager": manager,
        "manager2": manager2,
        "tech_user": tech_user,
        "desk_user": desk_user,
        "dual_user": dual_user,
        "tech_id": tech_id,
        "dual_tech_id": dual_tech_id,
        "job_id": job_id,
        "dual_job_id": dual_job_id,
        "part_a": part_a,
        "part_b": part_b,
        "shop": shop,
    }


def _submit_two_item_request(
    service: PartRequestService,
    env: dict[str, object],
    *,
    actor_key: str = "tech_user",
    job_key: str = "job_id",
    qty_a: Decimal = Decimal("4.000"),
    qty_b: Decimal = Decimal("2.500"),
) -> PartRequestRecord:
    return service.create_part_request(
        actor=env[actor_key],  # type: ignore[arg-type]
        job_id=env[job_key],  # type: ignore[arg-type]
        items=[
            PartRequestItemDraft(
                part_id=env["part_a"].part_id,  # type: ignore[attr-defined]
                requested_quantity=qty_a,
            ),
            PartRequestItemDraft(
                part_id=env["part_b"].part_id,  # type: ignore[attr-defined]
                requested_quantity=qty_b,
            ),
        ],
    )


def test_full_approval_records_reviewer_utc_timestamp_note_audit_and_no_stock_change(
    db_session: Session,
) -> None:
    env = _seed_review_env(db_session)
    service = PartRequestService(
        SqlAlchemyPartRequestRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )
    created = _submit_two_item_request(service, env)
    movements_before = db_session.execute(
        select(func.count()).select_from(stock_movement)
    ).scalar_one()

    reviewed = service.review_part_request(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=created.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=item.request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=item.requested_quantity,
            )
            for item in created.items
        ],
        review_note="  Approved for urgent mobile repair.  ",
        client_ip="10.0.0.10",
    )

    assert reviewed.request_status == PartRequestStatus.APPROVED
    assert reviewed.reviewed_by_user_id == env["manager"].user_id  # type: ignore[attr-defined]
    assert reviewed.reviewed_at is not None
    assert reviewed.reviewed_at.tzinfo == UTC
    assert reviewed.review_note == "Approved for urgent mobile repair."
    assert reviewed.requested_by_technician_employee_code == "TECH-201"
    assert reviewed.requested_by_technician_name == "Kasun Tech"
    assert all(item.item_status == PartRequestItemStatus.APPROVED for item in reviewed.items)
    assert all(item.approved_quantity == item.requested_quantity for item in reviewed.items)

    # Stock untouched & zero new stock movements
    qty_a = db_session.execute(
        select(stock_balance.c.quantity_on_hand).where(
            stock_balance.c.part_id == env["part_a"].part_id,  # type: ignore[attr-defined]
            stock_balance.c.stock_location_id == env["shop"].stock_location_id,  # type: ignore[attr-defined]
        )
    ).scalar_one()
    movements_after = db_session.execute(
        select(func.count()).select_from(stock_movement)
    ).scalar_one()
    assert Decimal(qty_a) == Decimal("30.000")
    assert movements_after == movements_before

    # Audit log recorded atomically
    audit_count = db_session.execute(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.action_type == "PART_REQUEST_REVIEWED",
            AuditLog.entity_id == created.part_request_id,
            AuditLog.actor_user_id == env["manager"].user_id,  # type: ignore[attr-defined]
        )
    ).scalar_one()
    assert audit_count == 1


def test_partial_approval_full_rejection_and_mixed_decisions(db_session: Session) -> None:
    env = _seed_review_env(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))

    # 1. Partial approval with NUMERIC(12,3) precision (0.001 of 0.002)
    req_partial = _submit_two_item_request(
        service, env, qty_a=Decimal("0.002"), qty_b=Decimal("2.500")
    )
    reviewed_partial = service.review_part_request(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=req_partial.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=req_partial.items[0].request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=Decimal("0.001"),
            ),
            PartRequestItemDecisionDraft(
                request_item_id=req_partial.items[1].request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=Decimal("2.500"),
            ),
        ],
    )
    assert reviewed_partial.request_status == PartRequestStatus.PARTIALLY_APPROVED
    assert reviewed_partial.items[0].item_status == PartRequestItemStatus.PARTIALLY_APPROVED
    assert reviewed_partial.items[0].approved_quantity == Decimal("0.001")
    assert reviewed_partial.items[1].item_status == PartRequestItemStatus.APPROVED
    assert reviewed_partial.review_note is None

    # 2. Mixed decision (one APPROVED, one REJECTED -> PARTIALLY_APPROVED)
    req_mixed = _submit_two_item_request(service, env)
    reviewed_mixed = service.review_part_request(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=req_mixed.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=req_mixed.items[0].request_item_id,
                decision=PartRequestItemDecision.APPROVE,
                approved_quantity=req_mixed.items[0].requested_quantity,
            ),
            PartRequestItemDecisionDraft(
                request_item_id=req_mixed.items[1].request_item_id,
                decision=PartRequestItemDecision.REJECT,
                approved_quantity=Decimal("0"),
            ),
        ],
        review_note="Battery approved; OLED rejected pending customer confirmation.",
    )
    assert reviewed_mixed.request_status == PartRequestStatus.PARTIALLY_APPROVED
    assert reviewed_mixed.items[0].item_status == PartRequestItemStatus.APPROVED
    assert reviewed_mixed.items[1].item_status == PartRequestItemStatus.REJECTED
    assert reviewed_mixed.items[1].approved_quantity == Decimal("0.000")

    # 3. Full rejection (all REJECTED -> REJECTED)
    req_reject = _submit_two_item_request(service, env)
    reviewed_reject = service.review_part_request(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=req_reject.part_request_id,
        decisions=[
            PartRequestItemDecisionDraft(
                request_item_id=item.request_item_id,
                decision=PartRequestItemDecision.REJECT,
                approved_quantity=Decimal("0.000"),
            )
            for item in req_reject.items
        ],
        review_note="Duplicate request.",
    )
    assert reviewed_reject.request_status == PartRequestStatus.REJECTED
    assert all(item.item_status == PartRequestItemStatus.REJECTED for item in reviewed_reject.items)
    assert all(item.approved_quantity == Decimal("0.000") for item in reviewed_reject.items)


def test_authorization_and_self_approval_guards_at_service_layer(db_session: Session) -> None:
    env = _seed_review_env(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    created = _submit_two_item_request(service, env)
    approve_all = [
        PartRequestItemDecisionDraft(
            request_item_id=item.request_item_id,
            decision=PartRequestItemDecision.APPROVE,
            approved_quantity=item.requested_quantity,
        )
        for item in created.items
    ]

    # Technician and Front Desk rejected on list, detail, and review
    for non_manager in (env["tech_user"], env["desk_user"]):
        with pytest.raises(ForbiddenError) as exc_list:
            service.list_part_requests_for_review(actor=non_manager)  # type: ignore[arg-type]
        assert exc_list.value.code == "INSUFFICIENT_PERMISSIONS"

        with pytest.raises(ForbiddenError) as exc_get:
            service.get_part_request_for_review(
                actor=non_manager,  # type: ignore[arg-type]
                part_request_id=created.part_request_id,
            )
        assert exc_get.value.code == "INSUFFICIENT_PERMISSIONS"

        with pytest.raises(ForbiddenError) as exc_rev:
            service.review_part_request(
                actor=non_manager,  # type: ignore[arg-type]
                part_request_id=created.part_request_id,
                decisions=approve_all,
            )
        assert exc_rev.value.code == "INSUFFICIENT_PERMISSIONS"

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
    with pytest.raises(ForbiddenError) as exc_inactive:
        service.review_part_request(
            actor=inactive_mgr,
            part_request_id=created.part_request_id,
            decisions=approve_all,
        )
    assert exc_inactive.value.code == "ACCOUNT_INACTIVE"

    # BR-030: dual-role Manager+Technician cannot approve their own request
    dual_req = _submit_two_item_request(service, env, actor_key="dual_user", job_key="dual_job_id")
    with pytest.raises(ForbiddenError) as exc_self:
        service.review_part_request(
            actor=env["dual_user"],  # type: ignore[arg-type]
            part_request_id=dual_req.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=item.requested_quantity,
                )
                for item in dual_req.items
            ],
        )
    assert exc_self.value.code == "SELF_APPROVAL_FORBIDDEN"


def test_quantity_validation_precision_and_no_silent_rounding(db_session: Session) -> None:
    env = _seed_review_env(db_session)
    repo = SqlAlchemyPartRequestRepository(db_session)
    service = PartRequestService(repo)
    created = _submit_two_item_request(service, env, qty_a=Decimal("4.000"), qty_b=Decimal("2.500"))
    item0, item1 = created.items[0], created.items[1]
    mgr = env["manager"]

    # Approved quantity exceeds requested quantity
    with pytest.raises(BusinessRuleError) as exc_exceed:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=created.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=Decimal("4.001"),
                ),
                PartRequestItemDecisionDraft(
                    request_item_id=item1.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=item1.requested_quantity,
                ),
            ],
        )
    assert exc_exceed.value.code == "APPROVED_QUANTITY_EXCEEDS_REQUESTED"

    # Zero, negative, NaN, Infinity, >3 decimal places (no silent rounding), overflow on APPROVE
    invalid_approve_qtys = [
        Decimal("0"),
        Decimal("-1.000"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("1.1234"),
        Decimal("1000000000.000"),
    ]
    for bad_qty in invalid_approve_qtys:
        with pytest.raises(BusinessRuleError) as exc_bad:
            service.review_part_request(
                actor=mgr,  # type: ignore[arg-type]
                part_request_id=created.part_request_id,
                decisions=[
                    PartRequestItemDecisionDraft(
                        request_item_id=item0.request_item_id,
                        decision=PartRequestItemDecision.APPROVE,
                        approved_quantity=bad_qty,
                    ),
                    PartRequestItemDecisionDraft(
                        request_item_id=item1.request_item_id,
                        decision=PartRequestItemDecision.REJECT,
                        approved_quantity=Decimal("0"),
                    ),
                ],
            )
        assert exc_bad.value.code == "INVALID_APPROVED_QUANTITY"

    # Direct repository call must ALSO reject >3 decimal places without silent rounding
    with pytest.raises(BusinessRuleError) as exc_repo_scale:
        repo.review(
            part_request_id=created.part_request_id,
            reviewer_user_id=mgr.user_id,  # type: ignore[attr-defined]
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=Decimal("1.9999"),
                ),
                PartRequestItemDecisionDraft(
                    request_item_id=item1.request_item_id,
                    decision=PartRequestItemDecision.REJECT,
                    approved_quantity=Decimal("0"),
                ),
            ],
        )
    assert exc_repo_scale.value.code == "INVALID_APPROVED_QUANTITY"

    # Non-zero quantity with REJECT must be rejected
    with pytest.raises(BusinessRuleError) as exc_rej_nonzero:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=created.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.REJECT,
                    approved_quantity=Decimal("1.000"),
                ),
                PartRequestItemDecisionDraft(
                    request_item_id=item1.request_item_id,
                    decision=PartRequestItemDecision.REJECT,
                    approved_quantity=Decimal("0"),
                ),
            ],
        )
    assert exc_rej_nonzero.value.code == "INVALID_APPROVED_QUANTITY"


def test_incomplete_unknown_duplicate_item_decisions_and_missing_request(
    db_session: Session,
) -> None:
    env = _seed_review_env(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    created = _submit_two_item_request(service, env)
    item0 = created.items[0]
    mgr = env["manager"]

    # Missing parts request -> 404
    with pytest.raises(NotFoundError) as exc_not_found:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=uuid.uuid4(),
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_not_found.value.code == "PART_REQUEST_NOT_FOUND"

    # Incomplete (only 1 of 2 items supplied)
    with pytest.raises(BusinessRuleError) as exc_incomplete:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=created.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=item0.requested_quantity,
                )
            ],
        )
    assert exc_incomplete.value.code == "INCOMPLETE_REVIEW_DECISIONS"

    # Unknown / foreign request_item_id
    with pytest.raises(BusinessRuleError) as exc_unknown:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=created.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=item0.requested_quantity,
                ),
                PartRequestItemDecisionDraft(
                    request_item_id=uuid.uuid4(),
                    decision=PartRequestItemDecision.REJECT,
                    approved_quantity=Decimal("0"),
                ),
            ],
        )
    assert exc_unknown.value.code == "INVALID_REQUEST_ITEM_ID"

    # Duplicate request_item_id
    with pytest.raises(BusinessRuleError) as exc_dup:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=created.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=Decimal("1"),
                ),
                PartRequestItemDecisionDraft(
                    request_item_id=item0.request_item_id,
                    decision=PartRequestItemDecision.REJECT,
                    approved_quantity=Decimal("0"),
                ),
            ],
        )
    assert exc_dup.value.code == "DUPLICATE_REQUEST_ITEM_IN_REVIEW"

    # Control characters in review_note
    with pytest.raises(BusinessRuleError) as exc_note:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=created.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=item.requested_quantity,
                )
                for item in created.items
            ],
            review_note="Invalid\x07note",
        )
    assert exc_note.value.code == "INVALID_REVIEW_NOTE"


def test_duplicate_conflicting_and_cancelled_review_attempts_rejected_with_conflict(
    db_session: Session,
) -> None:
    env = _seed_review_env(db_session)
    service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    mgr = env["manager"]
    mgr2 = env["manager2"]

    # 1. Approve then repeat approval & attempt conflicting rejection
    req1 = _submit_two_item_request(service, env)
    approve_req1 = [
        PartRequestItemDecisionDraft(
            request_item_id=item.request_item_id,
            decision=PartRequestItemDecision.APPROVE,
            approved_quantity=item.requested_quantity,
        )
        for item in req1.items
    ]
    reject_req1 = [
        PartRequestItemDecisionDraft(
            request_item_id=item.request_item_id,
            decision=PartRequestItemDecision.REJECT,
            approved_quantity=Decimal("0"),
        )
        for item in req1.items
    ]
    service.review_part_request(
        actor=mgr,  # type: ignore[arg-type]
        part_request_id=req1.part_request_id,
        decisions=approve_req1,
    )
    with pytest.raises(ConflictError) as exc_dup_approve:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=req1.part_request_id,
            decisions=approve_req1,
        )
    assert exc_dup_approve.value.code == "PART_REQUEST_ALREADY_REVIEWED"

    with pytest.raises(ConflictError) as exc_conflict_reject:
        service.review_part_request(
            actor=mgr2,  # type: ignore[arg-type]
            part_request_id=req1.part_request_id,
            decisions=reject_req1,
        )
    assert exc_conflict_reject.value.code == "PART_REQUEST_ALREADY_REVIEWED"

    # 2. Reject then repeat rejection & attempt conflicting approval
    req2 = _submit_two_item_request(service, env)
    reject_req2 = [
        PartRequestItemDecisionDraft(
            request_item_id=item.request_item_id,
            decision=PartRequestItemDecision.REJECT,
            approved_quantity=Decimal("0"),
        )
        for item in req2.items
    ]
    service.review_part_request(
        actor=mgr,  # type: ignore[arg-type]
        part_request_id=req2.part_request_id,
        decisions=reject_req2,
    )
    with pytest.raises(ConflictError) as exc_dup_reject:
        service.review_part_request(
            actor=mgr2,  # type: ignore[arg-type]
            part_request_id=req2.part_request_id,
            decisions=reject_req2,
        )
    assert exc_dup_reject.value.code == "PART_REQUEST_ALREADY_REVIEWED"

    # 3. Cancelled request cannot be reviewed
    req3 = _submit_two_item_request(service, env)
    db_session.execute(
        update(part_request)
        .where(part_request.c.part_request_id == req3.part_request_id)
        .values(request_status=PartRequestStatus.CANCELLED.value)
    )
    db_session.commit()
    with pytest.raises(ConflictError) as exc_cancelled:
        service.review_part_request(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=req3.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=item.requested_quantity,
                )
                for item in req3.items
            ],
        )
    assert exc_cancelled.value.code == "PART_REQUEST_ALREADY_REVIEWED"


def test_review_transaction_rollback_leaves_request_and_items_pending(db_session: Session) -> None:
    env = _seed_review_env(db_session)
    repo = SqlAlchemyPartRequestRepository(db_session)
    service = PartRequestService(repo)
    created = _submit_two_item_request(service, env)

    def _crash_audit(_record) -> None:
        raise RuntimeError("Simulated review audit failure")

    with pytest.raises(RuntimeError, match="Simulated review audit failure"):
        repo.review(
            part_request_id=created.part_request_id,
            reviewer_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=item.request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=item.requested_quantity,
                )
                for item in created.items
            ],
            review_note="Should roll back",
            audit_callback=_crash_audit,
        )

    header = (
        db_session.execute(
            select(
                part_request.c.request_status,
                part_request.c.reviewed_by_user_id,
                part_request.c.reviewed_at,
                part_request.c.review_note,
            ).where(part_request.c.part_request_id == created.part_request_id)
        )
        .mappings()
        .one()
    )
    assert header["request_status"] == "PENDING"
    assert header["reviewed_by_user_id"] is None
    assert header["reviewed_at"] is None
    assert header["review_note"] is None

    item_rows = (
        db_session.execute(
            select(
                part_request_item.c.item_status,
                part_request_item.c.approved_quantity,
            ).where(part_request_item.c.part_request_id == created.part_request_id)
        )
        .mappings()
        .all()
    )
    assert len(item_rows) == 2
    assert all(row["item_status"] == "PENDING" for row in item_rows)
    assert all(Decimal(row["approved_quantity"]) == Decimal("0.000") for row in item_rows)
