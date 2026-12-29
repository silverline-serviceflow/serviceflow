"""Unit, repository, service, rollback, and migration tests for M6-05 parts issue."""

import uuid
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, func, insert, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import hash_password
from app.db.base import Base
from app.models import domain  # noqa: F401
from app.models.domain import (
    customer,
    part_issue,
    part_issue_item,
    part_request,
    service_job,
    service_request,
    stock_balance,
    stock_location,
    stock_movement,
    technician,
    technician_assignment,
)
from app.models.security import AuditLog
from app.models.service_job import JobStatus
from app.repositories import part_issues as part_issues_repo_module
from app.repositories.part_issues import (
    ELIGIBLE_ISSUE_JOB_STATUSES,
    PartIssueItemDraft,
    SqlAlchemyPartIssueRepository,
)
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
from app.schemas.part_requests import PartRequestItemDecision, PartRequestStatus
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


def _seed_issue_env(
    db_session: Session,
    *,
    create_shop: bool = True,
    seed_opening_b: bool = True,
) -> dict[str, object]:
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
        phone="+94770000301",
        roles=[StaffRole.MANAGER],
        is_active=True,
    )
    tech_user = user_repo.create(
        full_name="Kasun Tech",
        email="tech@silverline.example.com",
        username="tech.user",
        password_hash=pw_hash,
        phone="+94770000302",
        roles=[StaffRole.TECHNICIAN],
        is_active=True,
    )
    desk_user = user_repo.create(
        full_name="Nimali Desk",
        email="desk@silverline.example.com",
        username="desk.user",
        password_hash=pw_hash,
        phone="+94770000303",
        roles=[StaffRole.FRONT_DESK],
        is_active=True,
    )

    tech_id = uuid.uuid4()
    db_session.execute(
        insert(technician).values(
            technician_id=tech_id,
            user_id=tech_user.user_id,
            employee_code="TECH-401",
            employment_status="ACTIVE",
        )
    )

    cust_id = uuid.uuid4()
    db_session.execute(
        insert(customer).values(
            customer_id=cust_id,
            customer_code="CUST-4001",
            full_name="Rohan Perera",
            phone_primary="+94771112299",
        )
    )
    sr_id = uuid.uuid4()
    db_session.execute(
        insert(service_request).values(
            request_id=sr_id,
            request_number="SR-2026-4001",
            customer_id=cust_id,
            created_by_user_id=desk_user.user_id,
            service_category="MOBILE_REPAIR",
            request_channel="WALK_IN",
            reported_issue="Display & battery replacement",
            request_status="CONVERTED",
        )
    )
    job_id = uuid.uuid4()
    now = datetime.now(UTC)
    db_session.execute(
        insert(service_job).values(
            job_id=job_id,
            job_number="JOB-2026-4001",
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
            job_id=job_id,
            technician_id=tech_id,
            assigned_by_user_id=manager.user_id,
            assignment_role="PRIMARY",
            assignment_status="ACTIVE",
            assigned_at=now,
        )
    )
    db_session.commit()

    part_repo = SqlAlchemyPartRepository(db_session)
    part_a = part_repo.create(
        sku="BAT-501",
        part_name="Phone Battery",
        unit_of_measure="PCS",
        reorder_level=Decimal("2.000"),
    )
    part_b = part_repo.create(
        sku="SCR-502",
        part_name="LCD Assembly",
        unit_of_measure="PCS",
        reorder_level=Decimal("2.000"),
    )

    shop = None
    if create_shop:
        loc_repo = SqlAlchemyStockLocationRepository(db_session)
        bal_repo = SqlAlchemyStockBalanceRepository(db_session)
        shop = loc_repo.create(location_name="Common Shop Store")
        bal_repo.record_opening_stock(
            part_id=part_a.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("10.000"),
            performed_by_user_id=manager.user_id,
            reference_note="Opening battery stock",
        )
        if seed_opening_b:
            bal_repo.record_opening_stock(
                part_id=part_b.part_id,
                stock_location_id=shop.stock_location_id,
                quantity=Decimal("5.000"),
                performed_by_user_id=manager.user_id,
                reference_note="Opening screen stock",
            )

    return {
        "manager": manager,
        "tech_user": tech_user,
        "desk_user": desk_user,
        "tech_id": tech_id,
        "job_id": job_id,
        "part_a": part_a,
        "part_b": part_b,
        "shop": shop,
    }


def _create_and_approve_request(
    db_session: Session,
    env: dict[str, object],
    *,
    qty_a: Decimal = Decimal("4.000"),
    qty_b: Decimal = Decimal("2.000"),
    approve_a: Decimal | None = None,
    reject_b: bool = False,
    leave_pending: bool = False,
) -> PartRequestRecord:
    req_service = PartRequestService(SqlAlchemyPartRequestRepository(db_session))
    created = req_service.create_part_request(
        actor=env["tech_user"],  # type: ignore[arg-type]
        job_id=env["job_id"],  # type: ignore[arg-type]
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
    if leave_pending:
        return created

    item_a = next(i for i in created.items if i.sku == "BAT-501")
    item_b = next(i for i in created.items if i.sku == "SCR-502")
    decisions = [
        PartRequestItemDecisionDraft(
            request_item_id=item_a.request_item_id,
            decision=PartRequestItemDecision.APPROVE,
            approved_quantity=approve_a if approve_a is not None else qty_a,
        ),
        PartRequestItemDecisionDraft(
            request_item_id=item_b.request_item_id,
            decision=(
                PartRequestItemDecision.REJECT if reject_b else PartRequestItemDecision.APPROVE
            ),
            approved_quantity=Decimal("0") if reject_b else qty_b,
        ),
    ]
    return req_service.review_part_request(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=created.part_request_id,
        decisions=decisions,
    )


def test_migration_0003_metadata_and_single_alembic_head() -> None:
    """Verify 0001->0002->0003 chain, single head, and nullable destination_location_id."""
    assert part_issue.c.source_location_id.nullable is False
    assert part_issue.c.destination_location_id.nullable is True

    backend_dir = Path(__file__).resolve().parents[1]
    cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    script = ScriptDirectory.from_config(cfg)

    heads = script.get_heads()
    assert len(heads) == 1
    head_revisions = [rev.revision for rev in script.walk_revisions(base="base", head=heads[0])]
    assert "0003" in head_revisions
    rev_0003 = script.get_revision("0003")
    assert rev_0003 is not None
    assert rev_0003.down_revision == "0002"
    rev_0002 = script.get_revision("0002")
    assert rev_0002 is not None
    assert rev_0002.down_revision == "0001"


def test_full_issue_partial_multi_batch_deducts_shop_writes_movement_and_audit(
    db_session: Session,
) -> None:
    env = _seed_issue_env(db_session)
    approved = _create_and_approve_request(db_session, env, qty_a=Decimal("4.000"))
    item_a = next(i for i in approved.items if i.sku == "BAT-501")
    item_b = next(i for i in approved.items if i.sku == "SCR-502")

    service = PartIssueService(
        SqlAlchemyPartIssueRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )

    # Batch 1: partial issue of item_a (1.500 of 4.000) + full issue of item_b (2.000)
    batch1 = service.issue_parts(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
        items=[
            PartIssueItemDraft(
                request_item_id=item_a.request_item_id,
                issued_quantity=Decimal("1.500"),
            ),
            PartIssueItemDraft(
                request_item_id=item_b.request_item_id,
                issued_quantity=Decimal("2.000"),
            ),
        ],
        notes="Batch 1 issue",
        reference_code="ISS-BATCH-01",
        client_ip="10.0.0.15",
    )

    assert batch1.source_location_id == env["shop"].stock_location_id  # type: ignore[attr-defined]
    assert batch1.destination_location_id is None
    assert batch1.issued_to_technician_id == env["tech_id"]
    assert batch1.issued_by_user_id == env["manager"].user_id  # type: ignore[attr-defined]
    assert batch1.issued_at.tzinfo == UTC
    assert batch1.notes == "[REF:ISS-BATCH-01] Batch 1 issue"
    assert len(batch1.items) == 2

    b1_a = next(i for i in batch1.items if i.sku == "BAT-501")
    b1_b = next(i for i in batch1.items if i.sku == "SCR-502")
    assert b1_a.issued_quantity == Decimal("1.500")
    assert b1_a.total_issued_quantity == Decimal("1.500")
    assert b1_a.remaining_approved_quantity == Decimal("2.500")
    assert b1_a.shop_balance_after == Decimal("8.500")
    assert b1_a.movement_id is not None

    assert b1_b.issued_quantity == Decimal("2.000")
    assert b1_b.remaining_approved_quantity == Decimal("0.000")
    assert b1_b.shop_balance_after == Decimal("3.000")

    # Duplicate reference_code rejected with 409
    with pytest.raises(ConflictError) as exc_dup_ref:
        service.issue_parts(
            actor=env["manager"],  # type: ignore[arg-type]
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("1.000"),
                )
            ],
            reference_code="iss-batch-01",
        )
    assert exc_dup_ref.value.code == "DUPLICATE_PART_ISSUE"

    # Batch 2: issue remaining 2.500 of item_a
    batch2 = service.issue_parts(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
        items=[
            PartIssueItemDraft(
                request_item_id=item_a.request_item_id,
                issued_quantity=Decimal("2.500"),
            )
        ],
        notes="Batch 2 final",
    )
    assert batch2.items[0].total_issued_quantity == Decimal("4.000")
    assert batch2.items[0].remaining_approved_quantity == Decimal("0.000")
    assert batch2.items[0].shop_balance_after == Decimal("6.000")

    # Batch 3 attempt after fully issued -> 409 NO_REMAINING_APPROVED_QUANTITY
    with pytest.raises(ConflictError) as exc_none_left:
        service.issue_parts(
            actor=env["manager"],  # type: ignore[arg-type]
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("0.001"),
                )
            ],
        )
    assert exc_none_left.value.code == "NO_REMAINING_APPROVED_QUANTITY"

    # Verify stock movements and audit logs
    issue_movements = (
        db_session.execute(select(stock_movement).where(stock_movement.c.movement_type == "ISSUE"))
        .mappings()
        .all()
    )
    assert len(issue_movements) == 3
    for mv in issue_movements:
        assert mv["from_location_id"] == env["shop"].stock_location_id  # type: ignore[attr-defined]
        assert mv["to_location_id"] is None
        assert mv["related_job_id"] == env["job_id"]
        assert mv["issue_item_id"] is not None
        assert mv["performed_by_user_id"] == env["manager"].user_id  # type: ignore[attr-defined]

    audit_count = db_session.execute(
        select(func.count()).select_from(AuditLog).where(AuditLog.action_type == "PART_ISSUED")
    ).scalar_one()
    assert audit_count == 2

    # Summary reflects 0 remaining and is_eligible_for_issue = False
    summary = service.get_request_issuance_summary(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
    )
    assert summary.issue_count == 2
    assert summary.is_eligible_for_issue is False
    assert all(i.remaining_approved_quantity == Decimal("0.000") for i in summary.items)


def test_authorization_unapproved_rejected_and_quantity_validations(db_session: Session) -> None:
    env = _seed_issue_env(db_session)
    service = PartIssueService(SqlAlchemyPartIssueRepository(db_session))
    approved = _create_and_approve_request(db_session, env, qty_a=Decimal("3.000"), reject_b=True)
    item_a = next(i for i in approved.items if i.sku == "BAT-501")
    item_b = next(i for i in approved.items if i.sku == "SCR-502")

    # Technician, Front Desk, and inactive Manager rejected
    for unauthorized in (env["tech_user"], env["desk_user"]):
        with pytest.raises(ForbiddenError) as exc_unauth:
            service.issue_parts(
                actor=unauthorized,  # type: ignore[arg-type]
                part_request_id=approved.part_request_id,
                items=[
                    PartIssueItemDraft(
                        request_item_id=item_a.request_item_id,
                        issued_quantity=Decimal("1"),
                    )
                ],
            )
        assert exc_unauth.value.code == "INSUFFICIENT_PERMISSIONS"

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
    with pytest.raises(ForbiddenError) as exc_inactive_mgr:
        service.issue_parts(
            actor=inactive_mgr,
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_inactive_mgr.value.code == "ACCOUNT_INACTIVE"

    # Rejected item cannot be issued
    with pytest.raises(BusinessRuleError) as exc_rej_item:
        service.issue_parts(
            actor=mgr,
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_b.request_item_id,
                    issued_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_rej_item.value.code == "REQUEST_ITEM_NOT_APPROVED"

    # PENDING and CANCELLED requests cannot be issued
    pending_req = _create_and_approve_request(db_session, env, leave_pending=True)
    with pytest.raises(BusinessRuleError) as exc_pending:
        service.issue_parts(
            actor=mgr,
            part_request_id=pending_req.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=pending_req.items[0].request_item_id,
                    issued_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_pending.value.code == "PART_REQUEST_NOT_APPROVED"

    db_session.execute(
        update(part_request)
        .where(part_request.c.part_request_id == pending_req.part_request_id)
        .values(request_status=PartRequestStatus.CANCELLED.value)
    )
    db_session.commit()
    with pytest.raises(BusinessRuleError) as exc_cancelled:
        service.issue_parts(
            actor=mgr,
            part_request_id=pending_req.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=pending_req.items[0].request_item_id,
                    issued_quantity=Decimal("1"),
                )
            ],
        )
    assert exc_cancelled.value.code == "PART_REQUEST_NOT_APPROVED"

    # Excess quantity (> approved_quantity)
    with pytest.raises(BusinessRuleError) as exc_excess:
        service.issue_parts(
            actor=mgr,
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("3.001"),
                )
            ],
        )
    assert exc_excess.value.code == "ISSUED_QUANTITY_EXCEEDS_APPROVED"

    # Zero, negative, NaN, Infinity, >3 decimal places
    for bad_qty in (
        Decimal("0"),
        Decimal("-1"),
        Decimal("NaN"),
        Decimal("Infinity"),
        Decimal("1.1234"),
    ):
        with pytest.raises(BusinessRuleError) as exc_bad_qty:
            service.issue_parts(
                actor=mgr,
                part_request_id=approved.part_request_id,
                items=[
                    PartIssueItemDraft(
                        request_item_id=item_a.request_item_id,
                        issued_quantity=bad_qty,
                    )
                ],
            )
        assert exc_bad_qty.value.code == "INVALID_ISSUED_QUANTITY"


def test_stock_validation_insufficient_missing_balance_inactive_location_and_part(
    db_session: Session,
) -> None:
    env = _seed_issue_env(db_session, seed_opening_b=False)
    approved = _create_and_approve_request(
        db_session, env, qty_a=Decimal("15.000"), qty_b=Decimal("1.000")
    )
    item_a = next(i for i in approved.items if i.sku == "BAT-501")
    item_b = next(i for i in approved.items if i.sku == "SCR-502")
    service = PartIssueService(SqlAlchemyPartIssueRepository(db_session))
    mgr = env["manager"]

    # 1. Insufficient SHOP stock (10.000 available, 12.000 requested)
    with pytest.raises(BusinessRuleError) as exc_insuff:
        service.issue_parts(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("12.000"),
                )
            ],
        )
    assert exc_insuff.value.code == "INSUFFICIENT_STOCK"

    # 2. Missing opening stock balance for part_b -> OPENING_STOCK_REQUIRED (never auto-created)
    with pytest.raises(BusinessRuleError) as exc_no_bal:
        service.issue_parts(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_b.request_item_id,
                    issued_quantity=Decimal("1.000"),
                )
            ],
        )
    assert exc_no_bal.value.code == "OPENING_STOCK_REQUIRED"

    # 3. Inactive part (deactivated after approval)
    part_repo = SqlAlchemyPartRepository(db_session)
    part_repo.update(env["part_a"].part_id, {"is_active": False})  # type: ignore[attr-defined]
    with pytest.raises(BusinessRuleError) as exc_inact_part:
        service.issue_parts(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("1.000"),
                )
            ],
        )
    assert exc_inact_part.value.code == "INACTIVE_PART"
    part_repo.update(env["part_a"].part_id, {"is_active": True})  # type: ignore[attr-defined]

    # 4. Inactive SHOP location (simulated DB corruption)
    db_session.execute(
        update(stock_location)
        .where(stock_location.c.stock_location_id == env["shop"].stock_location_id)  # type: ignore[attr-defined]
        .values(is_active=False)
    )
    db_session.commit()
    with pytest.raises(BusinessRuleError) as exc_inact_loc:
        service.issue_parts(
            actor=mgr,  # type: ignore[arg-type]
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("1.000"),
                )
            ],
        )
    assert exc_inact_loc.value.code == "INACTIVE_STOCK_LOCATION"


def test_transaction_rollback_restores_stock_and_leaves_no_partial_issue(
    db_session: Session,
) -> None:
    env = _seed_issue_env(db_session)
    approved = _create_and_approve_request(
        db_session, env, qty_a=Decimal("3.000"), qty_b=Decimal("8.000")
    )
    item_a = next(i for i in approved.items if i.sku == "BAT-501")
    item_b = next(i for i in approved.items if i.sku == "SCR-502")
    repo = SqlAlchemyPartIssueRepository(db_session)

    # 1. Multi-line failure: item_a has stock (10 >= 3), item_b lacks stock (5 < 8)
    with pytest.raises(BusinessRuleError) as exc_insuff:
        repo.create(
            part_request_id=approved.part_request_id,
            issued_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("3.000"),
                ),
                PartIssueItemDraft(
                    request_item_id=item_b.request_item_id,
                    issued_quantity=Decimal("8.000"),
                ),
            ],
        )
    assert exc_insuff.value.code == "INSUFFICIENT_STOCK"

    # 2. Mid-transaction crash in audit callback AFTER balance deducted and rows inserted
    def _crash_audit(_record) -> None:
        raise RuntimeError("Simulated issue audit failure")

    with pytest.raises(RuntimeError, match="Simulated issue audit failure"):
        repo.create(
            part_request_id=approved.part_request_id,
            issued_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("3.000"),
                ),
                PartIssueItemDraft(
                    request_item_id=item_b.request_item_id,
                    issued_quantity=Decimal("2.000"),
                ),
            ],
            audit_callback=_crash_audit,
        )

    assert db_session.execute(select(func.count()).select_from(part_issue)).scalar_one() == 0
    assert db_session.execute(select(func.count()).select_from(part_issue_item)).scalar_one() == 0
    assert (
        db_session.execute(
            select(func.count())
            .select_from(stock_movement)
            .where(stock_movement.c.movement_type == "ISSUE")
        ).scalar_one()
        == 0
    )
    bal_a = db_session.execute(
        select(stock_balance.c.quantity_on_hand).where(
            stock_balance.c.part_id == env["part_a"].part_id,  # type: ignore[attr-defined]
        )
    ).scalar_one()
    bal_b = db_session.execute(
        select(stock_balance.c.quantity_on_hand).where(
            stock_balance.c.part_id == env["part_b"].part_id,  # type: ignore[attr-defined]
        )
    ).scalar_one()
    assert Decimal(bal_a) == Decimal("10.000")
    assert Decimal(bal_b) == Decimal("5.000")


@pytest.mark.parametrize(
    "eligible_status",
    [JobStatus.ASSIGNED, JobStatus.IN_PROGRESS, JobStatus.ON_HOLD],
)
def test_issue_parts_succeeds_for_eligible_job_statuses(
    db_session: Session,
    eligible_status: JobStatus,
) -> None:
    env = _seed_issue_env(db_session)
    approved = _create_and_approve_request(db_session, env, qty_a=Decimal("2.000"))
    item_a = next(i for i in approved.items if i.sku == "BAT-501")

    db_session.execute(
        update(service_job)
        .where(service_job.c.job_id == env["job_id"])
        .values(current_status=eligible_status.value)
    )
    db_session.commit()

    service = PartIssueService(
        SqlAlchemyPartIssueRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )

    summary = service.get_request_issuance_summary(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
    )
    assert summary.is_eligible_for_issue is True

    created = service.issue_parts(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
        items=[
            PartIssueItemDraft(
                request_item_id=item_a.request_item_id,
                issued_quantity=Decimal("2.000"),
            )
        ],
        notes=f"Issue for {eligible_status.value} job",
    )

    assert created.job_id == env["job_id"]
    assert created.items[0].issued_quantity == Decimal("2.000")
    assert created.items[0].shop_balance_after == Decimal("8.000")


@pytest.mark.parametrize(
    "ineligible_status",
    [
        JobStatus.CREATED,
        JobStatus.AWAITING_CUSTOMER_APPROVAL,
        JobStatus.APPROVED,
        JobStatus.COMPLETED,
        JobStatus.CANCELLED,
        JobStatus.CLOSED,
    ],
)
def test_issue_parts_rejected_for_ineligible_job_statuses_with_clean_rollback(
    db_session: Session,
    ineligible_status: JobStatus,
) -> None:
    env = _seed_issue_env(db_session)
    approved = _create_and_approve_request(db_session, env, qty_a=Decimal("2.000"))
    item_a = next(i for i in approved.items if i.sku == "BAT-501")

    db_session.execute(
        update(service_job)
        .where(service_job.c.job_id == env["job_id"])
        .values(current_status=ineligible_status.value)
    )
    db_session.commit()

    service = PartIssueService(
        SqlAlchemyPartIssueRepository(db_session),
        audit_repo=SqlAlchemyAuditLogRepository(db_session),
    )

    summary = service.get_request_issuance_summary(
        actor=env["manager"],  # type: ignore[arg-type]
        part_request_id=approved.part_request_id,
    )
    assert summary.is_eligible_for_issue is False

    with pytest.raises(BusinessRuleError) as exc_info:
        service.issue_parts(
            actor=env["manager"],  # type: ignore[arg-type]
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("2.000"),
                )
            ],
        )

    assert exc_info.value.code == "JOB_NOT_ELIGIBLE_FOR_PART_ISSUE"
    assert ineligible_status.value in exc_info.value.message

    # Verify rollback left no part issues, movements, audits, or stock deductions
    assert db_session.execute(select(func.count()).select_from(part_issue)).scalar_one() == 0
    assert db_session.execute(select(func.count()).select_from(part_issue_item)).scalar_one() == 0
    assert (
        db_session.execute(
            select(func.count())
            .select_from(stock_movement)
            .where(stock_movement.c.movement_type == "ISSUE")
        ).scalar_one()
        == 0
    )
    assert (
        db_session.execute(
            select(func.count()).select_from(AuditLog).where(AuditLog.action_type == "PART_ISSUED")
        ).scalar_one()
        == 0
    )
    bal_a = db_session.execute(
        select(stock_balance.c.quantity_on_hand).where(
            stock_balance.c.part_id == env["part_a"].part_id,  # type: ignore[attr-defined]
        )
    ).scalar_one()
    assert Decimal(bal_a) == Decimal("10.000")


def test_issue_parts_rejects_unexpected_invalid_job_status_and_rolls_back(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Even a corrupted/unknown job status outside JobStatus enum must be rejected."""
    assert ELIGIBLE_ISSUE_JOB_STATUSES == frozenset({"ASSIGNED", "IN_PROGRESS", "ON_HOLD"})

    env = _seed_issue_env(db_session)
    approved = _create_and_approve_request(db_session, env, qty_a=Decimal("1.000"))
    item_a = next(i for i in approved.items if i.sku == "BAT-501")

    repo = SqlAlchemyPartIssueRepository(db_session)
    real_execute = db_session.execute
    rollback_calls = 0
    real_rollback = db_session.rollback

    def _spy_rollback() -> None:
        nonlocal rollback_calls
        rollback_calls += 1
        real_rollback()

    class _FakeJobMappingsResult:
        def mappings(self) -> "_FakeJobMappingsResult":
            return self

        def one_or_none(self) -> dict[str, object]:
            return {
                "job_id": env["job_id"],
                "job_number": "JOB-2026-4001",
                "current_status": "INVALID_UNKNOWN_STATUS",
            }

    def _intercept_execute(statement, *args, **kwargs):
        sql = str(statement)
        if "FROM service_job" in sql and "current_status" in sql:
            return _FakeJobMappingsResult()
        return real_execute(statement, *args, **kwargs)

    monkeypatch.setattr(db_session, "execute", _intercept_execute)
    monkeypatch.setattr(db_session, "rollback", _spy_rollback)

    with pytest.raises(BusinessRuleError) as exc_info:
        repo.create(
            part_request_id=approved.part_request_id,
            issued_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
            items=[
                PartIssueItemDraft(
                    request_item_id=item_a.request_item_id,
                    issued_quantity=Decimal("1.000"),
                )
            ],
        )

    assert exc_info.value.code == "JOB_NOT_ELIGIBLE_FOR_PART_ISSUE"
    assert "INVALID_UNKNOWN_STATUS" in exc_info.value.message
    assert rollback_calls == 1


def test_job_status_check_applies_for_share_row_lock_on_service_job_only(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify PostgreSQL path acquires FOR SHARE strictly on service_job before issuing."""
    env = _seed_issue_env(db_session)
    approved = _create_and_approve_request(db_session, env, qty_a=Decimal("1.000"))
    item_a = next(i for i in approved.items if i.sku == "BAT-501")

    repo = SqlAlchemyPartIssueRepository(db_session)
    executed_statements: list[object] = []
    real_execute = db_session.execute

    def _capture_execute(statement, *args, **kwargs):
        executed_statements.append(statement)
        return real_execute(statement, *args, **kwargs)

    monkeypatch.setattr(repo, "_is_postgresql", lambda: True)
    monkeypatch.setattr(
        part_issues_repo_module,
        "_issue_advisory_lock",
        lambda _db, _key: nullcontext(),
    )
    monkeypatch.setattr(db_session, "execute", _capture_execute)

    created = repo.create(
        part_request_id=approved.part_request_id,
        issued_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
        items=[
            PartIssueItemDraft(
                request_item_id=item_a.request_item_id,
                issued_quantity=Decimal("1.000"),
            )
        ],
    )
    assert created.items[0].issued_quantity == Decimal("1.000")

    pg_dialect = postgresql.dialect()
    compiled_sqls = [str(stmt.compile(dialect=pg_dialect)) for stmt in executed_statements]

    # Find the service_job status check statement and verify FOR SHARE on service_job only
    job_lock_indices = [
        idx
        for idx, sql in enumerate(compiled_sqls)
        if "FROM service_job" in sql and "current_status" in sql
    ]
    assert len(job_lock_indices) == 1
    job_lock_idx = job_lock_indices[0]
    job_stmt = executed_statements[job_lock_idx]
    job_sql = compiled_sqls[job_lock_idx]

    assert getattr(job_stmt, "_for_update_arg", None) is not None
    assert job_stmt._for_update_arg.read is True  # type: ignore[attr-defined]
    assert job_sql.endswith("FOR SHARE")
    assert "JOIN" not in job_sql.upper()

    # Confirm service_job FOR SHARE runs BEFORE inserting part_issue
    insert_indices = [
        idx for idx, sql in enumerate(compiled_sqls) if sql.startswith("INSERT INTO part_issue ")
    ]
    assert len(insert_indices) == 1
    assert job_lock_idx < insert_indices[0]

    # Confirm part_request lock targets ONLY part_request (no unnecessary lock on service_job)
    req_lock_sqls = [
        sql for sql in compiled_sqls if "FROM part_request " in sql and "FOR UPDATE" in sql
    ]
    assert len(req_lock_sqls) == 1
    assert "FOR UPDATE OF part_request" in req_lock_sqls[0]
    assert "service_job" not in req_lock_sqls[0]
