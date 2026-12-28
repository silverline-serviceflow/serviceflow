"""Live PostgreSQL 17 integration, migration, locking, and concurrency tests for M6-05."""

import os
import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from alembic import command as alembic_command
from app.api.dependencies import (
    get_failed_login_tracker_dep,
    get_login_rate_limiter_dep,
    get_token_revocation_store_dep,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import BusinessRuleError, ConflictError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import (
    InMemoryFailedLoginTracker,
    InMemoryLoginRateLimiter,
    InMemoryTokenRevocationStore,
    hash_password,
)
from app.db.session import dispose_engine, get_db_session, get_engine, get_session_factory
from app.main import create_application
from app.models.domain import (
    customer,
    part,
    part_issue,
    part_issue_item,
    part_request,
    part_request_item,
    service_job,
    service_request,
    stock_balance,
    stock_location,
    stock_movement,
    technician,
    technician_assignment,
)
from app.models.security import AppUser, AuditLog, UserRole
from app.models.service_job import JobStatus
from app.repositories.part_issues import PartIssueItemDraft, SqlAlchemyPartIssueRepository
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
from app.repositories.stock import (
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
)
from app.schemas.part_requests import PartRequestItemDecision
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
from tests.conftest import TEST_JWT_SECRET, TEST_STAFF_PASSWORD

RUN_DB_INTEGRATION = os.getenv("RUN_DB_INTEGRATION_TESTS") == "1"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not RUN_DB_INTEGRATION,
        reason="Set RUN_DB_INTEGRATION_TESTS=1 to run live PostgreSQL 17 M6-05 tests.",
    ),
]


def _alembic_config() -> AlembicConfig:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = AlembicConfig(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    return cfg


def _assert_postgres_17() -> int:
    get_settings.cache_clear()
    dispose_engine()
    engine = get_engine()
    assert engine.dialect.name == "postgresql"
    with engine.connect() as conn:
        version_num = int(
            conn.execute(
                text("SELECT CAST(current_setting('server_version_num') AS INTEGER)")
            ).scalar_one()
        )
    assert 170000 <= version_num < 180000, f"Expected PostgreSQL 17, got {version_num}"
    return version_num


@contextmanager
def _isolated_pg17_fixture(
    *,
    opening_lnb: Decimal = Decimal("20.000"),
    opening_cable: Decimal = Decimal("50.000"),
) -> Iterator[dict[str, object]]:
    """Seed isolated M6-05 records on live PostgreSQL 17 and clean them up in reverse FK order."""
    _assert_postgres_17()
    factory = get_session_factory()
    tag = uuid.uuid4().hex[:8]

    created_user_ids: list[uuid.UUID] = []
    created_tech_ids: list[uuid.UUID] = []
    created_part_ids: list[uuid.UUID] = []
    created_job_ids: list[uuid.UUID] = []
    customer_id = uuid.uuid4()
    sr_id = uuid.uuid4()
    shop_id: uuid.UUID | None = None
    created_shop_here = False

    with factory() as session:
        role_repo = SqlAlchemyRoleRepository(session)
        for role_def in STANDARD_ROLE_DEFINITIONS:
            role_repo.ensure_role(role_def.role_name, role_def.description)

        user_repo = SqlAlchemyStaffUserRepository(session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)

        manager = user_repo.create(
            full_name=f"PG17 Manager1 {tag}",
            email=f"pg17.mgr1.{tag}@silverline.example.com",
            username=f"pg17.mgr1.{tag}",
            password_hash=pw_hash,
            phone="+94771000001",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        manager2 = user_repo.create(
            full_name=f"PG17 Manager2 {tag}",
            email=f"pg17.mgr2.{tag}@silverline.example.com",
            username=f"pg17.mgr2.{tag}",
            password_hash=pw_hash,
            phone="+94771000002",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech_user = user_repo.create(
            full_name=f"PG17 Tech {tag}",
            email=f"pg17.tech.{tag}@silverline.example.com",
            username=f"pg17.tech.{tag}",
            password_hash=pw_hash,
            phone="+94771000003",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        desk_user = user_repo.create(
            full_name=f"PG17 Desk {tag}",
            email=f"pg17.desk.{tag}@silverline.example.com",
            username=f"pg17.desk.{tag}",
            password_hash=pw_hash,
            phone="+94771000004",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )
        created_user_ids.extend(
            [manager.user_id, manager2.user_id, tech_user.user_id, desk_user.user_id]
        )

        tech_id = uuid.uuid4()
        created_tech_ids.append(tech_id)
        session.execute(
            insert(technician).values(
                technician_id=tech_id,
                user_id=tech_user.user_id,
                employee_code=f"PG-{tag[:6]}",
                employment_status="ACTIVE",
            )
        )

        session.execute(
            insert(customer).values(
                customer_id=customer_id,
                customer_code=f"C-{tag[:8]}",
                full_name=f"PG17 Customer {tag}",
                phone_primary="+94779990001",
            )
        )
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number=f"SR-PG-{tag}",
                customer_id=customer_id,
                created_by_user_id=desk_user.user_id,
                service_category="DTV_REPAIR",
                request_channel="PHONE",
                reported_issue="PostgreSQL 17 integration test",
                request_status="CONVERTED",
            )
        )
        job_id = uuid.uuid4()
        created_job_ids.append(job_id)
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                job_id=job_id,
                job_number=f"JOB-PG-{tag}",
                request_id=sr_id,
                created_by_user_id=manager.user_id,
                job_type="DTV_REPAIR",
                service_mode="ON_SITE",
                priority="HIGH",
                current_status="IN_PROGRESS",
                received_at=now,
            )
        )
        session.execute(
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
        session.commit()

        part_repo = SqlAlchemyPartRepository(session)
        part_lnb = part_repo.create(
            sku=f"PG-LNB-{tag}",
            part_name="PG17 Ku-Band LNB",
            unit_of_measure="PCS",
            reorder_level=Decimal("2.000"),
        )
        part_cable = part_repo.create(
            sku=f"PG-CBL-{tag}",
            part_name="PG17 Coaxial Cable",
            unit_of_measure="MTR",
            reorder_level=Decimal("10.000"),
        )
        created_part_ids.extend([part_lnb.part_id, part_cable.part_id])

        loc_repo = SqlAlchemyStockLocationRepository(session)
        existing_shop = loc_repo.get_common_shop_location()
        if existing_shop is None:
            shop = loc_repo.create(location_name="Common Shop Store")
            created_shop_here = True
        else:
            shop = existing_shop
        shop_id = shop.stock_location_id

        bal_repo = SqlAlchemyStockBalanceRepository(session)
        bal_repo.record_opening_stock(
            part_id=part_lnb.part_id,
            stock_location_id=shop_id,
            quantity=opening_lnb,
            performed_by_user_id=manager.user_id,
            reference_note=f"PG17 opening LNB {tag}",
        )
        bal_repo.record_opening_stock(
            part_id=part_cable.part_id,
            stock_location_id=shop_id,
            quantity=opening_cable,
            performed_by_user_id=manager.user_id,
            reference_note=f"PG17 opening cable {tag}",
        )

    try:
        yield {
            "tag": tag,
            "manager": manager,
            "manager2": manager2,
            "tech_user": tech_user,
            "desk_user": desk_user,
            "tech_id": tech_id,
            "job_id": job_id,
            "part_lnb": part_lnb,
            "part_cable": part_cable,
            "shop_id": shop_id,
        }
    finally:
        with factory() as cleanup:
            req_ids = list(
                cleanup.scalars(
                    select(part_request.c.part_request_id).where(
                        part_request.c.job_id.in_(created_job_ids)
                    )
                )
            )
            issue_ids = (
                list(
                    cleanup.scalars(
                        select(part_issue.c.part_issue_id).where(
                            part_issue.c.part_request_id.in_(req_ids)
                        )
                    )
                )
                if req_ids
                else []
            )
            cleanup.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(created_user_ids)))
            cleanup.execute(
                delete(stock_movement).where(stock_movement.c.part_id.in_(created_part_ids))
            )
            if issue_ids:
                cleanup.execute(
                    delete(part_issue_item).where(part_issue_item.c.part_issue_id.in_(issue_ids))
                )
                cleanup.execute(delete(part_issue).where(part_issue.c.part_issue_id.in_(issue_ids)))
            if req_ids:
                cleanup.execute(
                    delete(part_request_item).where(
                        part_request_item.c.part_request_id.in_(req_ids)
                    )
                )
                cleanup.execute(
                    delete(part_request).where(part_request.c.part_request_id.in_(req_ids))
                )
            cleanup.execute(
                delete(stock_balance).where(stock_balance.c.part_id.in_(created_part_ids))
            )
            if created_shop_here and shop_id is not None:
                cleanup.execute(
                    delete(stock_location).where(stock_location.c.stock_location_id == shop_id)
                )
            cleanup.execute(delete(part).where(part.c.part_id.in_(created_part_ids)))
            cleanup.execute(
                delete(technician_assignment).where(
                    technician_assignment.c.job_id.in_(created_job_ids)
                )
            )
            cleanup.execute(delete(service_job).where(service_job.c.job_id.in_(created_job_ids)))
            cleanup.execute(delete(service_request).where(service_request.c.request_id == sr_id))
            cleanup.execute(delete(customer).where(customer.c.customer_id == customer_id))
            cleanup.execute(
                delete(technician).where(technician.c.technician_id.in_(created_tech_ids))
            )
            cleanup.execute(delete(UserRole).where(UserRole.user_id.in_(created_user_ids)))
            cleanup.execute(delete(AppUser).where(AppUser.user_id.in_(created_user_ids)))
            cleanup.commit()


def _create_approved_request_pg17(
    session: Session,
    env: dict[str, object],
    *,
    qty_lnb: Decimal = Decimal("5.000"),
    qty_cable: Decimal = Decimal("10.000"),
) -> object:
    req_service = PartRequestService(SqlAlchemyPartRequestRepository(session))
    created = req_service.create_part_request(
        actor=env["tech_user"],  # type: ignore[arg-type]
        job_id=env["job_id"],  # type: ignore[arg-type]
        items=[
            PartRequestItemDraft(
                part_id=env["part_lnb"].part_id,  # type: ignore[attr-defined]
                requested_quantity=qty_lnb,
            ),
            PartRequestItemDraft(
                part_id=env["part_cable"].part_id,  # type: ignore[attr-defined]
                requested_quantity=qty_cable,
            ),
        ],
    )
    return req_service.review_part_request(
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
        review_note="Approved on PostgreSQL 17",
    )


def test_postgres17_migration_0003_nullability_and_safe_downgrade() -> None:
    """Verify PG 17 migration 0003 nullability, clean head->0002->head, and NULL-row safeguard."""
    _assert_postgres_17()
    cfg = _alembic_config()
    script = ScriptDirectory.from_config(cfg)
    heads = script.get_heads()
    assert len(heads) == 1
    expected_head = heads[0]

    def _inspect_state() -> tuple[str, str, str]:
        with get_engine().connect() as conn:
            rev = str(conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one())
            cols = {
                row["column_name"]: row["is_nullable"]
                for row in conn.execute(
                    text(
                        "SELECT column_name, is_nullable FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND table_name = 'part_issue' "
                        "AND column_name IN ('source_location_id', 'destination_location_id')"
                    )
                )
                .mappings()
                .all()
            }
        return rev, cols["source_location_id"], cols["destination_location_id"]

    # 1. Confirm current migrated state is at Alembic head with nullable destination_location_id
    rev, src_null, dst_null = _inspect_state()
    assert rev == expected_head
    assert src_null == "NO"
    assert dst_null == "YES"

    # 2. Verify clean downgrade head -> 0002 and re-upgrade 0002 -> head (no NULL rows present)
    dispose_engine()
    alembic_command.downgrade(cfg, "0002")
    rev_down, src_down, dst_down = _inspect_state()
    assert rev_down == "0002"
    assert src_down == "NO"
    assert dst_down == "NO"

    # Verify M4-01 migration 0002 sequences remain intact at revision 0002
    with get_engine().connect() as conn:
        seqs = set(
            conn.scalars(text("SELECT sequencename FROM pg_sequences WHERE schemaname = 'public'"))
        )
    assert {"customer_code_seq", "request_number_seq", "job_number_seq"} <= seqs

    dispose_engine()
    alembic_command.upgrade(cfg, "head")
    rev_up, src_up, dst_up = _inspect_state()
    assert rev_up == expected_head
    assert src_up == "NO"
    assert dst_up == "YES"

    # 3. Verify downgrade 0003 -> 0002 FAILS SAFELY when a NULL destination_location_id row exists
    with _isolated_pg17_fixture() as env:
        factory = get_session_factory()
        with factory() as session:
            approved = _create_approved_request_pg17(session, env, qty_lnb=Decimal("2.000"))
            item_lnb = next(
                i
                for i in approved.items  # type: ignore[attr-defined]
                if i.part_id == env["part_lnb"].part_id  # type: ignore[attr-defined]
            )
            issue_service = PartIssueService(
                SqlAlchemyPartIssueRepository(session),
                audit_repo=SqlAlchemyAuditLogRepository(session),
            )
            created_issue = issue_service.issue_parts(
                actor=env["manager"],  # type: ignore[arg-type]
                part_request_id=approved.part_request_id,  # type: ignore[attr-defined]
                items=[
                    PartIssueItemDraft(
                        request_item_id=item_lnb.request_item_id,
                        issued_quantity=Decimal("2.000"),
                    )
                ],
                client_ip="127.0.0.1",
            )
            assert created_issue.destination_location_id is None

        # Close pooled connections before running Alembic DDL downgrade attempt
        dispose_engine()
        with pytest.raises(RuntimeError, match="Cannot downgrade migration 0003 to 0002"):
            alembic_command.downgrade(cfg, "0002")

        # Schema, Alembic version, and NULL issue row must all remain completely intact
        rev_after, _, dst_after = _inspect_state()
        assert rev_after == expected_head
        assert dst_after == "YES"
        with get_session_factory()() as verify_session:
            still_present = verify_session.execute(
                select(part_issue.c.destination_location_id).where(
                    part_issue.c.part_issue_id == created_issue.part_issue_id
                )
            ).one()
            assert still_present[0] is None


def test_postgres17_m605_issue_workflow_partial_rollback_and_audit() -> None:
    """Verify live PG 17 issuing, SHOP deduction, ISSUE movement, partial batches, & rollback."""
    with _isolated_pg17_fixture(
        opening_lnb=Decimal("10.000"),
        opening_cable=Decimal("20.000"),
    ) as env:
        factory = get_session_factory()
        with factory() as session:
            approved = _create_approved_request_pg17(
                session,
                env,
                qty_lnb=Decimal("4.000"),
                qty_cable=Decimal("5.000"),
            )
            item_lnb = next(
                i
                for i in approved.items  # type: ignore[attr-defined]
                if i.part_id == env["part_lnb"].part_id  # type: ignore[attr-defined]
            )
            item_cable = next(
                i
                for i in approved.items  # type: ignore[attr-defined]
                if i.part_id == env["part_cable"].part_id  # type: ignore[attr-defined]
            )
            issue_repo = SqlAlchemyPartIssueRepository(session)
            issue_service = PartIssueService(
                issue_repo,
                audit_repo=SqlAlchemyAuditLogRepository(session),
            )

            # Batch 1: partial LNB (1.500 of 4.000) + full cable (5.000)
            b1 = issue_service.issue_parts(
                actor=env["manager"],  # type: ignore[arg-type]
                part_request_id=approved.part_request_id,  # type: ignore[attr-defined]
                items=[
                    PartIssueItemDraft(
                        request_item_id=item_lnb.request_item_id,
                        issued_quantity=Decimal("1.500"),
                    ),
                    PartIssueItemDraft(
                        request_item_id=item_cable.request_item_id,
                        issued_quantity=Decimal("5.000"),
                    ),
                ],
                notes="PG17 batch 1",
                reference_code="PG-REF-01",
                client_ip="192.168.10.25",
            )
            assert b1.destination_location_id is None
            b1_lnb = next(i for i in b1.items if i.part_id == env["part_lnb"].part_id)  # type: ignore[attr-defined]
            assert b1_lnb.remaining_approved_quantity == Decimal("2.500")
            assert b1_lnb.shop_balance_after == Decimal("8.500")

            # Duplicate reference code blocked under PG advisory lock
            with pytest.raises(ConflictError) as exc_dup:
                issue_service.issue_parts(
                    actor=env["manager"],  # type: ignore[arg-type]
                    part_request_id=approved.part_request_id,  # type: ignore[attr-defined]
                    items=[
                        PartIssueItemDraft(
                            request_item_id=item_lnb.request_item_id,
                            issued_quantity=Decimal("0.500"),
                        )
                    ],
                    reference_code="pg-ref-01",
                )
            assert exc_dup.value.code == "DUPLICATE_PART_ISSUE"

            # Exceeding remaining approved quantity blocked (3.000 > 2.500)
            with pytest.raises(BusinessRuleError) as exc_exceed:
                issue_service.issue_parts(
                    actor=env["manager"],  # type: ignore[arg-type]
                    part_request_id=approved.part_request_id,  # type: ignore[attr-defined]
                    items=[
                        PartIssueItemDraft(
                            request_item_id=item_lnb.request_item_id,
                            issued_quantity=Decimal("3.000"),
                        )
                    ],
                )
            assert exc_exceed.value.code == "ISSUED_QUANTITY_EXCEEDS_APPROVED"

            # Simulated audit crash rolls back balance deduction, issue, and movement completely
            def _crash(_record) -> None:
                raise RuntimeError("PG17 rollback probe")

            with pytest.raises(RuntimeError, match="PG17 rollback probe"):
                issue_repo.create(
                    part_request_id=approved.part_request_id,  # type: ignore[attr-defined]
                    issued_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
                    items=[
                        PartIssueItemDraft(
                            request_item_id=item_lnb.request_item_id,
                            issued_quantity=Decimal("2.500"),
                        )
                    ],
                    audit_callback=_crash,
                )

            # Balance still 8.500 after rolled-back attempt
            bal_mid = session.execute(
                select(stock_balance.c.quantity_on_hand).where(
                    stock_balance.c.part_id == env["part_lnb"].part_id,  # type: ignore[attr-defined]
                    stock_balance.c.stock_location_id == env["shop_id"],
                )
            ).scalar_one()
            assert Decimal(bal_mid) == Decimal("8.500")

            # Batch 2 succeeds for remaining 2.500
            b2 = issue_service.issue_parts(
                actor=env["manager"],  # type: ignore[arg-type]
                part_request_id=approved.part_request_id,  # type: ignore[attr-defined]
                items=[
                    PartIssueItemDraft(
                        request_item_id=item_lnb.request_item_id,
                        issued_quantity=Decimal("2.500"),
                    )
                ],
                client_ip="192.168.10.26",
            )
            assert b2.items[0].remaining_approved_quantity == Decimal("0.000")
            assert b2.items[0].shop_balance_after == Decimal("6.000")

            # Batch 3 after full issuance rejected with 409
            with pytest.raises(ConflictError) as exc_exhausted:
                issue_service.issue_parts(
                    actor=env["manager"],  # type: ignore[arg-type]
                    part_request_id=approved.part_request_id,  # type: ignore[attr-defined]
                    items=[
                        PartIssueItemDraft(
                            request_item_id=item_lnb.request_item_id,
                            issued_quantity=Decimal("0.001"),
                        )
                    ],
                )
            assert exc_exhausted.value.code == "NO_REMAINING_APPROVED_QUANTITY"

            # Confirm PostgreSQL ISSUE stock_movement & JSONB/INET audit_log records
            mv_rows = (
                session.execute(
                    select(stock_movement).where(
                        stock_movement.c.part_id.in_(
                            [
                                env["part_lnb"].part_id,  # type: ignore[attr-defined]
                                env["part_cable"].part_id,  # type: ignore[attr-defined]
                            ]
                        ),
                        stock_movement.c.movement_type == "ISSUE",
                    )
                )
                .mappings()
                .all()
            )
            assert len(mv_rows) == 3
            assert all(r["from_location_id"] == env["shop_id"] for r in mv_rows)
            assert all(r["to_location_id"] is None for r in mv_rows)

            audit_rows = session.scalars(
                select(AuditLog).where(
                    AuditLog.action_type == "PART_ISSUED",
                    AuditLog.entity_id.in_([b1.part_issue_id, b2.part_issue_id]),
                )
            ).all()
            assert len(audit_rows) == 2
            assert {str(r.ip_address) for r in audit_rows} == {"192.168.10.25", "192.168.10.26"}


def test_postgres17_m605_concurrent_issues_advisory_and_row_locking() -> None:
    """Verify real PostgreSQL 17 FOR UPDATE & 64-bit pg_advisory_xact_lock(hashtextextended)."""
    with _isolated_pg17_fixture(opening_lnb=Decimal("10.000")) as env:
        base_settings = get_settings()
        test_settings = Settings(
            _env_file=None,
            app_name="Silverline ServiceFlow PG17 Concurrency Test",
            app_env="test",
            debug=False,
            database_url=base_settings.database_url,
            cors_origins=["http://localhost:3000"],
            jwt_secret_key=TEST_JWT_SECRET,
            jwt_algorithm="HS256",
            jwt_access_token_expire_minutes=30,
        )
        revocation_store = InMemoryTokenRevocationStore()
        rate_limiter = InMemoryLoginRateLimiter(max_attempts=200, max_ip_attempts=400)
        failed_tracker = InMemoryFailedLoginTracker(max_attempts=100)

        app = create_application(settings=test_settings)
        app.dependency_overrides[get_settings] = lambda: test_settings
        app.dependency_overrides[get_db_session] = get_db_session
        app.dependency_overrides[get_token_revocation_store_dep] = lambda: revocation_store
        app.dependency_overrides[get_login_rate_limiter_dep] = lambda: rate_limiter
        app.dependency_overrides[get_failed_login_tracker_dep] = lambda: failed_tracker

        factory = get_session_factory()
        with factory() as session:
            req1 = _create_approved_request_pg17(session, env, qty_lnb=Decimal("6.000"))
            req2 = _create_approved_request_pg17(session, env, qty_lnb=Decimal("6.000"))
            req1_item = next(
                i
                for i in req1.items  # type: ignore[attr-defined]
                if i.part_id == env["part_lnb"].part_id  # type: ignore[attr-defined]
            )
            req2_item = next(
                i
                for i in req2.items  # type: ignore[attr-defined]
                if i.part_id == env["part_lnb"].part_id  # type: ignore[attr-defined]
            )

        with TestClient(app) as client:
            mgr1_login = client.post(
                "/api/v1/auth/login",
                json={
                    "username": env["manager"].username,  # type: ignore[attr-defined]
                    "password": TEST_STAFF_PASSWORD,
                },
            )
            mgr2_login = client.post(
                "/api/v1/auth/login",
                json={
                    "username": env["manager2"].username,  # type: ignore[attr-defined]
                    "password": TEST_STAFF_PASSWORD,
                },
            )
            assert mgr1_login.status_code == 200
            assert mgr2_login.status_code == 200
            h1 = {"Authorization": f"Bearer {mgr1_login.json()['access_token']}"}
            h2 = {"Authorization": f"Bearer {mgr2_login.json()['access_token']}"}

            with factory() as session:
                req3 = _create_approved_request_pg17(session, env, qty_lnb=Decimal("4.000"))
                req3_item = next(
                    i
                    for i in req3.items  # type: ignore[attr-defined]
                    if i.part_id == env["part_lnb"].part_id  # type: ignore[attr-defined]
                )

            # 1. Same-request concurrent full issue (req1 approved for 6.000; SHOP stock 10.000)
            p_same = {
                "part_request_id": str(req1.part_request_id),  # type: ignore[attr-defined]
                "items": [
                    {
                        "request_item_id": str(req1_item.request_item_id),
                        "issued_quantity": "6.000",
                    }
                ],
            }

            def _post(headers: dict[str, str], payload: dict[str, object]):
                return client.post("/api/v1/part-issues", headers=headers, json=payload)

            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_post, h1, p_same)
                f2 = pool.submit(_post, h2, p_same)
                r1, r2 = f1.result(), f2.result()

            assert sorted([r1.status_code, r2.status_code]) == [201, 409]
            loser = r1 if r1.status_code == 409 else r2
            assert loser.json()["code"] == "NO_REMAINING_APPROVED_QUANTITY"

            # 2. Cross-request same-part stock race: only 4.000 LNB left in SHOP; req2 and req3
            #    concurrently request 4.000 -> one 201 (SHOP -> 0.000), one 422 INSUFFICIENT_STOCK
            p_req2 = {
                "part_request_id": str(req2.part_request_id),  # type: ignore[attr-defined]
                "items": [
                    {
                        "request_item_id": str(req2_item.request_item_id),
                        "issued_quantity": "4.000",
                    }
                ],
            }
            p_req3 = {
                "part_request_id": str(req3.part_request_id),  # type: ignore[attr-defined]
                "items": [
                    {
                        "request_item_id": str(req3_item.request_item_id),
                        "issued_quantity": "4.000",
                    }
                ],
            }
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_a = pool.submit(_post, h1, p_req2)
                f_b = pool.submit(_post, h2, p_req3)
                ra, rb = f_a.result(), f_b.result()

            assert sorted([ra.status_code, rb.status_code]) == [201, 422]
            loser2 = ra if ra.status_code == 422 else rb
            assert loser2.json()["code"] == "INSUFFICIENT_STOCK"

        # Final SHOP balance must be exactly 0.000 (never negative) with 2 ISSUE movements
        with factory() as verify_session:
            final_qty = verify_session.execute(
                select(stock_balance.c.quantity_on_hand).where(
                    stock_balance.c.part_id == env["part_lnb"].part_id,  # type: ignore[attr-defined]
                    stock_balance.c.stock_location_id == env["shop_id"],
                )
            ).scalar_one()
            mv_count = verify_session.execute(
                select(func.count())
                .select_from(stock_movement)
                .where(
                    stock_movement.c.part_id == env["part_lnb"].part_id,  # type: ignore[attr-defined]
                    stock_movement.c.movement_type == "ISSUE",
                )
            ).scalar_one()
        assert Decimal(final_qty) == Decimal("0.000")
        assert mv_count == 2


def test_postgres17_m605_job_status_validation_and_for_share_concurrency() -> None:
    """Verify PG 17 FOR SHARE locking on service_job prevents concurrent completion races."""
    with _isolated_pg17_fixture(opening_lnb=Decimal("10.000")) as env:
        factory = get_session_factory()
        job_id = env["job_id"]
        part_lnb = env["part_lnb"]

        with factory() as setup_session:
            req_in_progress = _create_approved_request_pg17(
                setup_session, env, qty_lnb=Decimal("2.000")
            )
            req_race = _create_approved_request_pg17(setup_session, env, qty_lnb=Decimal("2.000"))
            item_in_progress = next(
                i
                for i in req_in_progress.items  # type: ignore[attr-defined]
                if i.part_id == part_lnb.part_id  # type: ignore[attr-defined]
            )
            item_race = next(
                i
                for i in req_race.items  # type: ignore[attr-defined]
                if i.part_id == part_lnb.part_id  # type: ignore[attr-defined]
            )

        # Scenario 1: While parts issuing transaction is open (paused in audit_callback),
        # service_job is locked FOR SHARE: concurrent FOR UPDATE NOWAIT fails (blocking
        # concurrent completion/closure), while FOR SHARE NOWAIT succeeds.
        lock_acquired = threading.Event()
        release_issue = threading.Event()
        issue_errors: list[BaseException] = []

        def _issue_with_pause() -> None:
            try:
                with factory() as issue_session:
                    repo = SqlAlchemyPartIssueRepository(issue_session)

                    def _pause_before_commit(_record) -> None:
                        lock_acquired.set()
                        assert release_issue.wait(timeout=10.0)

                    repo.create(
                        part_request_id=req_in_progress.part_request_id,  # type: ignore[attr-defined]
                        issued_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
                        items=[
                            PartIssueItemDraft(
                                request_item_id=item_in_progress.request_item_id,
                                issued_quantity=Decimal("2.000"),
                            )
                        ],
                        audit_callback=_pause_before_commit,
                    )
            except BaseException as exc:  # pragma: no cover - surfaced below
                issue_errors.append(exc)
                lock_acquired.set()

        t_issue = threading.Thread(target=_issue_with_pause, daemon=True)
        t_issue.start()
        assert lock_acquired.wait(timeout=10.0)

        try:
            # Concurrent FOR UPDATE NOWAIT (simulating job completion/closure) must be blocked
            with factory() as updater_session:
                with pytest.raises(OperationalError):
                    updater_session.execute(
                        select(service_job.c.job_id)
                        .where(service_job.c.job_id == job_id)
                        .with_for_update(nowait=True)
                    )
                updater_session.rollback()

            # Concurrent FOR SHARE NOWAIT must succeed (proving shared, not exclusive, lock)
            with factory() as reader_session:
                shared_row = reader_session.execute(
                    select(service_job.c.job_id)
                    .where(service_job.c.job_id == job_id)
                    .with_for_update(read=True, nowait=True)
                ).one_or_none()
                assert shared_row is not None
                reader_session.rollback()
        finally:
            release_issue.set()
            t_issue.join(timeout=10.0)

        assert not issue_errors

        # Scenario 2: Job completion transaction holds FOR UPDATE on service_job first;
        # concurrent parts issue blocks on FOR SHARE, then sees COMPLETED after commit
        # and rejects with JOB_NOT_ELIGIBLE_FOR_PART_ISSUE without deducting stock.
        issue_started = threading.Event()
        issue_finished = threading.Event()
        race_outcome: list[BaseException] = []

        with factory() as completion_session:
            completion_session.execute(
                select(service_job.c.job_id).where(service_job.c.job_id == job_id).with_for_update()
            ).one()

            def _issue_while_completing() -> None:
                try:
                    with factory() as race_session:
                        issue_started.set()
                        service = PartIssueService(SqlAlchemyPartIssueRepository(race_session))
                        service.issue_parts(
                            actor=env["manager"],  # type: ignore[arg-type]
                            part_request_id=req_race.part_request_id,  # type: ignore[attr-defined]
                            items=[
                                PartIssueItemDraft(
                                    request_item_id=item_race.request_item_id,
                                    issued_quantity=Decimal("2.000"),
                                )
                            ],
                        )
                except BaseException as exc:
                    race_outcome.append(exc)
                finally:
                    issue_finished.set()

            t_race = threading.Thread(target=_issue_while_completing, daemon=True)
            t_race.start()
            assert issue_started.wait(timeout=5.0)
            # Issue transaction must stay blocked while completion holds FOR UPDATE
            assert not issue_finished.wait(timeout=0.3)

            completion_session.execute(
                update(service_job)
                .where(service_job.c.job_id == job_id)
                .values(current_status=JobStatus.COMPLETED.value, completed_at=datetime.now(UTC))
            )
            completion_session.commit()

            t_race.join(timeout=10.0)

        assert len(race_outcome) == 1
        assert isinstance(race_outcome[0], BusinessRuleError)
        assert race_outcome[0].code == "JOB_NOT_ELIGIBLE_FOR_PART_ISSUE"

        # Verify SHOP balance reflects only Scenario 1 (10.000 - 2.000 = 8.000), not Scenario 2
        with factory() as verify_session:
            bal = verify_session.execute(
                select(stock_balance.c.quantity_on_hand).where(
                    stock_balance.c.part_id == part_lnb.part_id,  # type: ignore[attr-defined]
                    stock_balance.c.stock_location_id == env["shop_id"],
                )
            ).scalar_one()
            assert Decimal(bal) == Decimal("8.000")
