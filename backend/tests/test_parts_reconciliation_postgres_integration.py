"""Live PostgreSQL 17 integration, closure-gate & concurrency tests for M6-08 reconciliation."""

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

from app.api.dependencies import (
    get_failed_login_tracker_dep,
    get_login_rate_limiter_dep,
    get_token_revocation_store_dep,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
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
from app.repositories.part_returns import PartReturnItemDraft, SqlAlchemyPartReturnRepository
from app.repositories.parts import SqlAlchemyPartRepository
from app.repositories.parts_reconciliation import SqlAlchemyPartsReconciliationRepository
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
from app.schemas.part_returns import PartReturnItemCondition
from app.schemas.parts_reconciliation import ReconciliationDiscrepancyType
from app.services.part_consumptions import PartConsumptionService
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
from app.services.part_returns import PartReturnService
from app.services.parts_reconciliation import PartsReconciliationService
from tests.conftest import TEST_JWT_SECRET, TEST_STAFF_PASSWORD

RUN_DB_INTEGRATION = os.getenv("RUN_DB_INTEGRATION_TESTS") == "1"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not RUN_DB_INTEGRATION,
        reason="Set RUN_DB_INTEGRATION_TESTS=1 to run live PostgreSQL 17 M6-08 tests.",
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
def _isolated_pg17_m608_env(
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
            full_name=f"PG17 M608 Mgr {tag}",
            email=f"pg17.m608.mgr.{tag}@silverline.example.com",
            username=f"pg17.m608.mgr.{tag}",
            password_hash=pw_hash,
            phone="+94774000001",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech_user = user_repo.create(
            full_name=f"PG17 M608 Tech {tag}",
            email=f"pg17.m608.tech.{tag}@silverline.example.com",
            username=f"pg17.m608.tech.{tag}",
            password_hash=pw_hash,
            phone="+94774000002",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        desk_user = user_repo.create(
            full_name=f"PG17 M608 Desk {tag}",
            email=f"pg17.m608.desk.{tag}@silverline.example.com",
            username=f"pg17.m608.desk.{tag}",
            password_hash=pw_hash,
            phone="+94774000003",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )
        created_user_ids.extend([manager.user_id, tech_user.user_id, desk_user.user_id])

        session.execute(
            insert(technician).values(
                technician_id=tech_id,
                user_id=tech_user.user_id,
                employee_code=f"R8-{tag[:6]}",
                employment_status="ACTIVE",
            )
        )
        session.execute(
            insert(customer).values(
                customer_id=customer_id,
                customer_code=f"R8-{tag[:8]}",
                full_name=f"PG17 M608 Cust {tag}",
                phone_primary="+94779993333",
            )
        )
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number=f"SR-R8-{tag}",
                customer_id=customer_id,
                created_by_user_id=desk_user.user_id,
                service_category="MOBILE_REPAIR",
                request_channel="WALK_IN",
                reported_issue="M6-08 PG17 test",
                request_status="CONVERTED",
            )
        )
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                job_id=job_id,
                job_number=f"JOB-R8-{tag}",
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
            sku=f"PG-R8-{tag}",
            part_name="PG17 Recon Part",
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
            reference_note=f"PG17 M608 opening {tag}",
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


def test_postgres17_m608_reconciliation_closure_gate_audit_and_rollback() -> None:
    """Verify PG 17 reconciliation, closure gate, JSONB/INET audit, & rollback."""
    with _isolated_pg17_m608_env(issued_qty=Decimal("5.000")) as env:
        factory = get_session_factory()
        with factory() as session:
            cons_svc = PartConsumptionService(SqlAlchemyPartConsumptionRepository(session))
            ret_svc = PartReturnService(SqlAlchemyPartReturnRepository(session))
            repo = SqlAlchemyPartsReconciliationRepository(session)
            rec_svc = PartsReconciliationService(
                repo, audit_repo=SqlAlchemyAuditLogRepository(session)
            )

            cons_svc.record_consumption(
                actor=env["tech_user"],  # type: ignore[arg-type]
                issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                consumed_quantity=Decimal("2.000"),
            )
            ret_svc.record_return(
                actor=env["tech_user"],  # type: ignore[arg-type]
                part_issue_id=env["part_issue_id"],  # type: ignore[arg-type]
                items=[
                    PartReturnItemDraft(
                        issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                        returned_quantity=Decimal("1.000"),
                        item_condition=PartReturnItemCondition.GOOD,
                    )
                ],
            )

            # Closure gate blocks while 2.000 remains outstanding
            with pytest.raises(ConflictError) as exc_gate:
                rec_svc.assert_job_reconciled_for_closure(job_id=env["job_id"])  # type: ignore[arg-type]
            assert exc_gate.value.code == "JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS"

            # Simulated audit crash rolls back discrepancy adjustment completely
            def _crash(_rec) -> None:
                raise RuntimeError("PG17 reconciliation rollback probe")

            with pytest.raises(RuntimeError, match="PG17 reconciliation rollback probe"):
                repo.create_discrepancy_adjustment(
                    manager_user_id=env["manager"].user_id,  # type: ignore[attr-defined]
                    manager_user_name=env["manager"].full_name,  # type: ignore[attr-defined]
                    issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                    adjustment_quantity=Decimal("2.000"),
                    discrepancy_type=ReconciliationDiscrepancyType.LOST,
                    reason="Rollback test",
                    audit_callback=_crash,
                )

            # Manager reconciles remaining 2.000 -> closure gate passes
            adj = rec_svc.record_discrepancy_adjustment(
                actor=env["manager"],  # type: ignore[arg-type]
                issue_item_id=env["issue_item_id"],  # type: ignore[arg-type]
                adjustment_quantity=Decimal("2.000"),
                discrepancy_type=ReconciliationDiscrepancyType.LOST,
                reason="Confirmed field loss on PG17",
                reference_code="PG-REC-01",
                client_ip="192.168.40.21",
            )
            assert adj.is_reconciled is True

            gate = rec_svc.assert_job_reconciled_for_closure(job_id=env["job_id"])  # type: ignore[arg-type]
            assert gate.can_close_job is True

            # Verify SHOP balance is 16.000 (20 - 5 issued + 1 GOOD return; adj unchanged)
            bal = Decimal(
                session.execute(
                    select(stock_balance.c.quantity_on_hand).where(
                        stock_balance.c.part_id == env["part_id"],
                        stock_balance.c.stock_location_id == env["shop_id"],
                    )
                ).scalar_one()
            )
            assert bal == Decimal("16.000")

            # Verify JSONB + INET audit row
            audit = session.scalar(
                select(AuditLog).where(
                    AuditLog.action_type == "PART_RECONCILIATION_ADJUSTED",
                    AuditLog.entity_id == env["issue_item_id"],
                )
            )
            assert audit is not None
            assert str(audit.ip_address) == "192.168.40.21"


def test_postgres17_m608_concurrent_discrepancy_and_consumption_race() -> None:
    """Verify PG 17 FOR UPDATE prevents negative outstanding across M6-08 + M6-06 races."""
    with _isolated_pg17_m608_env(issued_qty=Decimal("5.000")) as env:
        base_settings = get_settings()
        test_settings = Settings(
            _env_file=None,
            app_name="Silverline ServiceFlow PG17 M608 Concurrency Test",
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
            mgr_login = client.post(
                "/api/v1/auth/login",
                json={
                    "username": env["manager"].username,  # type: ignore[attr-defined]
                    "password": TEST_STAFF_PASSWORD,
                },
            )
            tech_login = client.post(
                "/api/v1/auth/login",
                json={
                    "username": env["tech_user"].username,  # type: ignore[attr-defined]
                    "password": TEST_STAFF_PASSWORD,
                },
            )
            assert mgr_login.status_code == 200
            assert tech_login.status_code == 200
            mgr_h = {"Authorization": f"Bearer {mgr_login.json()['access_token']}"}
            tech_h = {"Authorization": f"Bearer {tech_login.json()['access_token']}"}
            issue_item_id = str(env["issue_item_id"])

            # 1. Two concurrent 4.000 discrepancy adjustments on 5.000 -> [201, 422]
            p_adj = {
                "issue_item_id": issue_item_id,
                "adjustment_quantity": "4.000",
                "discrepancy_type": "LOST",
                "reason": "PG17 concurrent discrepancy write-off",
            }
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(
                    client.post,
                    "/api/v1/parts-reconciliation/discrepancies",
                    headers=mgr_h,
                    json=p_adj,
                )
                f2 = pool.submit(
                    client.post,
                    "/api/v1/parts-reconciliation/discrepancies",
                    headers=mgr_h,
                    json=p_adj,
                )
                r1, r2 = f1.result(), f2.result()
            assert sorted([r1.status_code, r2.status_code]) == [201, 422]

            # 2. Concurrent M6-08 adjust (1.000) vs M6-06 consume (1.000) on 1.000 -> [201, 409]
            p_last_adj = {
                "issue_item_id": issue_item_id,
                "adjustment_quantity": "1.000",
                "discrepancy_type": "DAMAGED_WRITE_OFF",
                "reason": "PG17 final unit write-off race",
            }
            p_last_cons = {"issue_item_id": issue_item_id, "consumed_quantity": "1.000"}
            with ThreadPoolExecutor(max_workers=2) as pool:
                fa = pool.submit(
                    client.post,
                    "/api/v1/parts-reconciliation/discrepancies",
                    headers=mgr_h,
                    json=p_last_adj,
                )
                fc = pool.submit(
                    client.post,
                    "/api/v1/part-consumptions",
                    headers=tech_h,
                    json=p_last_cons,
                )
                ra, rc = fa.result(), fc.result()
            assert sorted([ra.status_code, rc.status_code]) == [201, 409]

        # Confirm zero negative outstanding: consumed + adjusted == 5.000 exactly
        with get_session_factory()() as verify:
            tot_cons = Decimal(
                verify.execute(
                    select(func.coalesce(func.sum(part_consumption.c.consumed_quantity), 0)).where(
                        part_consumption.c.issue_item_id == env["issue_item_id"]
                    )
                ).scalar_one()
            )
            tot_adj = Decimal(
                verify.execute(
                    select(func.coalesce(func.sum(stock_movement.c.quantity), 0)).where(
                        stock_movement.c.issue_item_id == env["issue_item_id"],
                        stock_movement.c.consumption_id.is_(None),
                        stock_movement.c.return_item_id.is_(None),
                        stock_movement.c.movement_type.in_(["ADJUSTMENT", "DAMAGE"]),
                    )
                ).scalar_one()
            )
        assert tot_cons + tot_adj == Decimal("5.000")
