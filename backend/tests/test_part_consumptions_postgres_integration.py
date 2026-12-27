"""Live PostgreSQL 17 integration, locking, and concurrency tests for M6-06 consumption."""

import os
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.exc import IntegrityError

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
    part_consumption,
    part_issue,
    part_issue_item,
    part_request,
    part_request_item,
    part_return,
    part_return_item,
    service_job,
    service_request,
    stock_balance,
    stock_location,
    stock_movement,
    technician,
    technician_assignment,
)
from app.models.security import AppUser, AuditLog, UserRole
from app.repositories.part_consumptions import SqlAlchemyPartConsumptionRepository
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
from app.services.part_consumptions import PartConsumptionService
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
from tests.conftest import TEST_JWT_SECRET, TEST_STAFF_PASSWORD

RUN_DB_INTEGRATION = os.getenv("RUN_DB_INTEGRATION_TESTS") == "1"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not RUN_DB_INTEGRATION,
        reason="Set RUN_DB_INTEGRATION_TESTS=1 to run live PostgreSQL 17 M6-06 tests.",
    ),
]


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
    assert 170000 <= version_num < 180000
    return version_num


@contextmanager
def _isolated_pg17_m606_env(
    *, issued_qty: Decimal = Decimal("5.000")
) -> Iterator[dict[str, object]]:
    """Seed isolated M6-02..M6-05 records on live PostgreSQL 17 and clean up in reverse FK order."""
    _assert_postgres_17()
    factory = get_session_factory()
    tag = uuid.uuid4().hex[:8]

    created_user_ids: list[uuid.UUID] = []
    customer_id = uuid.uuid4()
    sr_id = uuid.uuid4()
    job_id = uuid.uuid4()
    tech_id = uuid.uuid4()
    created_shop_here = False
    shop_id: uuid.UUID | None = None
    part_id: uuid.UUID | None = None

    with factory() as session:
        role_repo = SqlAlchemyRoleRepository(session)
        for role_def in STANDARD_ROLE_DEFINITIONS:
            role_repo.ensure_role(role_def.role_name, role_def.description)

        user_repo = SqlAlchemyStaffUserRepository(session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)

        manager = user_repo.create(
            full_name=f"PG17 M606 Mgr {tag}",
            email=f"pg17.m606.mgr.{tag}@silverline.example.com",
            username=f"pg17.m606.mgr.{tag}",
            password_hash=pw_hash,
            phone="+94772000001",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech_user = user_repo.create(
            full_name=f"PG17 M606 Tech {tag}",
            email=f"pg17.m606.tech.{tag}@silverline.example.com",
            username=f"pg17.m606.tech.{tag}",
            password_hash=pw_hash,
            phone="+94772000002",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        desk_user = user_repo.create(
            full_name=f"PG17 M606 Desk {tag}",
            email=f"pg17.m606.desk.{tag}@silverline.example.com",
            username=f"pg17.m606.desk.{tag}",
            password_hash=pw_hash,
            phone="+94772000003",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )
        created_user_ids.extend([manager.user_id, tech_user.user_id, desk_user.user_id])

        session.execute(
            insert(technician).values(
                technician_id=tech_id,
                user_id=tech_user.user_id,
                employee_code=f"C6-{tag[:6]}",
                employment_status="ACTIVE",
            )
        )
        session.execute(
            insert(customer).values(
                customer_id=customer_id,
                customer_code=f"C6-{tag[:8]}",
                full_name=f"PG17 M606 Cust {tag}",
                phone_primary="+94779991111",
            )
        )
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number=f"SR-C6-{tag}",
                customer_id=customer_id,
                created_by_user_id=desk_user.user_id,
                service_category="MOBILE_REPAIR",
                request_channel="WALK_IN",
                reported_issue="M6-06 PG17 test",
                request_status="CONVERTED",
            )
        )
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                job_id=job_id,
                job_number=f"JOB-C6-{tag}",
                request_id=sr_id,
                created_by_user_id=manager.user_id,
                job_type="MOBILE_REPAIR",
                service_mode="IN_STORE",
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

        part_rec = SqlAlchemyPartRepository(session).create(
            sku=f"PG-C6-{tag}",
            part_name="PG17 Consumption Part",
            unit_of_measure="PCS",
            reorder_level=Decimal("2.000"),
        )
        part_id = part_rec.part_id

        loc_repo = SqlAlchemyStockLocationRepository(session)
        existing_shop = loc_repo.get_common_shop_location()
        if existing_shop is None:
            shop = loc_repo.create(location_name="Common Shop Store")
            created_shop_here = True
        else:
            shop = existing_shop
        shop_id = shop.stock_location_id

        SqlAlchemyStockBalanceRepository(session).record_opening_stock(
            part_id=part_id,
            stock_location_id=shop_id,
            quantity=Decimal("20.000"),
            performed_by_user_id=manager.user_id,
            reference_note=f"PG17 M606 opening {tag}",
        )

        req_svc = PartRequestService(SqlAlchemyPartRequestRepository(session))
        req = req_svc.create_part_request(
            actor=tech_user,
            job_id=job_id,
            items=[PartRequestItemDraft(part_id=part_id, requested_quantity=issued_qty)],
        )
        approved = req_svc.review_part_request(
            actor=manager,
            part_request_id=req.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=req.items[0].request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=issued_qty,
                )
            ],
        )
        issued = PartIssueService(SqlAlchemyPartIssueRepository(session)).issue_parts(
            actor=manager,
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=approved.items[0].request_item_id,
                    issued_quantity=issued_qty,
                )
            ],
        )
        issue_item_id = issued.items[0].issue_item_id

    try:
        yield {
            "manager": manager,
            "tech_user": tech_user,
            "tech_id": tech_id,
            "job_id": job_id,
            "part_id": part_id,
            "shop_id": shop_id,
            "part_issue_id": issued.part_issue_id,
            "issue_item_id": issue_item_id,
        }
    finally:
        with factory() as cleanup:
            req_ids = list(
                cleanup.scalars(
                    select(part_request.c.part_request_id).where(part_request.c.job_id == job_id)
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
            issue_item_ids = (
                list(
                    cleanup.scalars(
                        select(part_issue_item.c.issue_item_id).where(
                            part_issue_item.c.part_issue_id.in_(issue_ids)
                        )
                    )
                )
                if issue_ids
                else []
            )
            cleanup.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(created_user_ids)))
            if part_id is not None:
                cleanup.execute(delete(stock_movement).where(stock_movement.c.part_id == part_id))
            if issue_item_ids:
                cleanup.execute(
                    delete(part_return_item).where(
                        part_return_item.c.issue_item_id.in_(issue_item_ids)
                    )
                )
                cleanup.execute(
                    delete(part_consumption).where(
                        part_consumption.c.issue_item_id.in_(issue_item_ids)
                    )
                )
                cleanup.execute(
                    delete(part_issue_item).where(
                        part_issue_item.c.issue_item_id.in_(issue_item_ids)
                    )
                )
            if issue_ids:
                cleanup.execute(
                    delete(part_return).where(part_return.c.part_issue_id.in_(issue_ids))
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
            if part_id is not None:
                cleanup.execute(delete(stock_balance).where(stock_balance.c.part_id == part_id))
            if created_shop_here and shop_id is not None:
                cleanup.execute(
                    delete(stock_location).where(stock_location.c.stock_location_id == shop_id)
                )
            if part_id is not None:
                cleanup.execute(delete(part).where(part.c.part_id == part_id))
            cleanup.execute(
                delete(technician_assignment).where(technician_assignment.c.job_id == job_id)
            )
            cleanup.execute(delete(service_job).where(service_job.c.job_id == job_id))
            cleanup.execute(delete(service_request).where(service_request.c.request_id == sr_id))
            cleanup.execute(delete(customer).where(customer.c.customer_id == customer_id))
            cleanup.execute(delete(technician).where(technician.c.technician_id == tech_id))
            cleanup.execute(delete(UserRole).where(UserRole.user_id.in_(created_user_ids)))
            cleanup.execute(delete(AppUser).where(AppUser.user_id.in_(created_user_ids)))
            cleanup.commit()


def test_postgres17_m606_consumption_workflow_no_double_deduction_and_rollback() -> None:
    """Verify PG 17 consumption, CONSUMPTION movement, JSONB/INET audit, & rollback."""
    with _isolated_pg17_m606_env(issued_qty=Decimal("5.000")) as env:
        factory = get_session_factory()
        with factory() as session:
            repo = SqlAlchemyPartConsumptionRepository(session)
            svc = PartConsumptionService(repo, audit_repo=SqlAlchemyAuditLogRepository(session))

            c1 = svc.record_consumption(
                actor=env["tech_user"],  # type: ignore[arg-type]
                issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                consumed_quantity=Decimal("2.000"),
                reference_code="PG-CONS-01",
                client_ip="192.168.20.11",
            )
            assert c1.outstanding_quantity == Decimal("3.000")
            assert c1.movement_id is not None

            # Duplicate reference code rejected
            with pytest.raises(ConflictError) as exc_dup:
                svc.record_consumption(
                    actor=env["tech_user"],  # type: ignore[arg-type]
                    issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                    consumed_quantity=Decimal("1.000"),
                    reference_code="pg-cons-01",
                )
            assert exc_dup.value.code == "DUPLICATE_PART_CONSUMPTION"

            # Over-consumption rejected (3.500 > 3.000)
            with pytest.raises(BusinessRuleError) as exc_over:
                svc.record_consumption(
                    actor=env["tech_user"],  # type: ignore[arg-type]
                    issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                    consumed_quantity=Decimal("3.500"),
                )
            assert exc_over.value.code == "CONSUMED_QUANTITY_EXCEEDS_OUTSTANDING"

            # Simulated audit crash rolls back completely
            def _crash(_record) -> None:
                raise RuntimeError("PG17 consumption rollback probe")

            with pytest.raises(RuntimeError, match="PG17 consumption rollback probe"):
                repo.create(
                    technician_user_id=env["tech_user"].user_id,  # type: ignore[attr-defined]
                    issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                    consumed_quantity=Decimal("3.000"),
                    audit_callback=_crash,
                )

            # SHOP balance remains 15.000 (not double-deducted)
            bal = Decimal(
                session.execute(
                    select(stock_balance.c.quantity_on_hand).where(
                        stock_balance.c.part_id == env["part_id"],
                        stock_balance.c.stock_location_id == env["shop_id"],
                    )
                ).scalar_one()
            )
            assert bal == Decimal("15.000")

            # Verify 1 CONSUMPTION movement & 1 PART_CONSUMED audit row with INET IP
            mv_count = session.execute(
                select(func.count())
                .select_from(stock_movement)
                .where(
                    stock_movement.c.part_id == env["part_id"],
                    stock_movement.c.movement_type == "CONSUMPTION",
                )
            ).scalar_one()
            assert mv_count == 1
            audit = session.scalar(
                select(AuditLog).where(
                    AuditLog.action_type == "PART_CONSUMED",
                    AuditLog.entity_id == c1.consumption_id,
                )
            )
            assert audit is not None
            assert str(audit.ip_address) == "192.168.20.11"


def test_postgres17_m606_concurrent_consumption_locking() -> None:
    """Verify real PG 17 FOR UPDATE + 64-bit pg_advisory_xact_lock prevents over-consumption."""
    with _isolated_pg17_m606_env(issued_qty=Decimal("5.000")) as env:
        base_settings = get_settings()
        test_settings = Settings(
            _env_file=None,
            app_name="Silverline ServiceFlow PG17 M606 Concurrency Test",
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

        with TestClient(app) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={
                    "username": env["tech_user"].username,  # type: ignore[attr-defined]
                    "password": TEST_STAFF_PASSWORD,
                },
            )
            assert login.status_code == 200
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            issue_item_id = str(env["issue_item_id"])

            def _post(qty: str):
                return client.post(
                    "/api/v1/part-consumptions",
                    headers=headers,
                    json={"issue_item_id": issue_item_id, "consumed_quantity": qty},
                )

            # 1. Two concurrent 4.000 consumptions on 5.000 issued -> [201, 422]
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(_post, "4.000")
                f2 = pool.submit(_post, "4.000")
                r1, r2 = f1.result(), f2.result()
            assert sorted([r1.status_code, r2.status_code]) == [201, 422]
            loser = r1 if r1.status_code == 422 else r2
            assert loser.json()["code"] == "CONSUMED_QUANTITY_EXCEEDS_OUTSTANDING"

            # 2. Two concurrent 1.000 consumptions on remaining 1.000 -> [201, 409]
            with ThreadPoolExecutor(max_workers=2) as pool:
                fa = pool.submit(_post, "1.000")
                fb = pool.submit(_post, "1.000")
                ra, rb = fa.result(), fb.result()
            assert sorted([ra.status_code, rb.status_code]) == [201, 409]
            loser2 = ra if ra.status_code == 409 else rb
            assert loser2.json()["code"] == "NO_OUTSTANDING_QUANTITY"

        # Confirm exact total consumed = 5.000 and 2 CONSUMPTION movements
        with get_session_factory()() as verify:
            total_consumed = Decimal(
                verify.execute(
                    select(func.coalesce(func.sum(part_consumption.c.consumed_quantity), 0)).where(
                        part_consumption.c.issue_item_id == env["issue_item_id"]
                    )
                ).scalar_one()
            )
            mv_count = verify.execute(
                select(func.count())
                .select_from(stock_movement)
                .where(
                    stock_movement.c.part_id == env["part_id"],
                    stock_movement.c.movement_type == "CONSUMPTION",
                )
            ).scalar_one()
        assert total_consumed == Decimal("5.000")
        assert mv_count == 2


def test_postgres17_m606_br019_with_returns_check_constraint_and_duplicate_ref_race() -> None:
    """Verify PG 17 BR-019 return subtraction, CHECK > 0 constraint, and duplicate ref_code race."""
    with _isolated_pg17_m606_env(issued_qty=Decimal("5.000")) as env:
        factory = get_session_factory()
        with factory() as session:
            # 1. Direct DB CHECK constraint rejects non-positive consumed_quantity
            with pytest.raises(IntegrityError):
                session.execute(
                    insert(part_consumption).values(
                        consumption_id=uuid.uuid4(),
                        issue_item_id=env["issue_item_id"],
                        consumed_by_technician_id=env["tech_id"],
                        recorded_by_user_id=env["tech_user"].user_id,  # type: ignore[attr-defined]
                        consumed_quantity=Decimal("0.000"),
                        consumed_at=datetime.now(UTC),
                    )
                )
                session.flush()
            session.rollback()

            # 2. Seed a 2.000 return item and verify BR-019 caps consumption at 3.000
            ret_id = uuid.uuid4()
            session.execute(
                insert(part_return).values(
                    part_return_id=ret_id,
                    part_issue_id=env["part_issue_id"],
                    returned_by_technician_id=env["tech_id"],
                    received_by_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
                    returned_at=datetime.now(UTC),
                )
            )
            session.execute(
                insert(part_return_item).values(
                    return_item_id=uuid.uuid4(),
                    part_return_id=ret_id,
                    issue_item_id=env["issue_item_id"],
                    returned_quantity=Decimal("2.000"),
                    item_condition="GOOD",
                )
            )
            session.commit()

            svc = PartConsumptionService(SqlAlchemyPartConsumptionRepository(session))
            summary = svc.get_issue_item_outstanding(
                actor=env["tech_user"],  # type: ignore[arg-type]
                issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
            )
            assert summary.issued_quantity == Decimal("5.000")
            assert summary.total_returned_quantity == Decimal("2.000")
            assert summary.outstanding_quantity == Decimal("3.000")

            with pytest.raises(BusinessRuleError) as exc_exceed:
                svc.record_consumption(
                    actor=env["tech_user"],  # type: ignore[arg-type]
                    issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                    consumed_quantity=Decimal("3.001"),
                )
            assert exc_exceed.value.code == "CONSUMED_QUANTITY_EXCEEDS_OUTSTANDING"

        # 3. Two concurrent PG 17 requests with same reference_code -> [201, 409]
        def _consume_with_ref() -> str:
            with factory() as worker_session:
                worker_svc = PartConsumptionService(
                    SqlAlchemyPartConsumptionRepository(worker_session)
                )
                try:
                    worker_svc.record_consumption(
                        actor=env["tech_user"],  # type: ignore[arg-type]
                        issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                        consumed_quantity=Decimal("1.500"),
                        reference_code="PG-RACE-REF-01",
                    )
                    return "OK"
                except ConflictError as exc:
                    return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_consume_with_ref)
            f2 = pool.submit(_consume_with_ref)
            outcomes = sorted([f1.result(), f2.result()])
        assert outcomes == ["DUPLICATE_PART_CONSUMPTION", "OK"]

        with factory() as verify:
            final_summary = PartConsumptionService(
                SqlAlchemyPartConsumptionRepository(verify)
            ).get_issue_item_outstanding(
                actor=env["manager"],  # type: ignore[arg-type]
                issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
            )
            assert final_summary.total_consumed_quantity == Decimal("1.500")
            assert final_summary.total_returned_quantity == Decimal("2.000")
            assert final_summary.outstanding_quantity == Decimal("1.500")
