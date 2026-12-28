"""Live PostgreSQL 17 integration tests for M6-09 movement ledger & inventory reports."""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import delete, insert, select, text

from app.core.config import get_settings
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import hash_password
from app.db.session import dispose_engine, get_engine, get_session_factory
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
from app.repositories.stock import (
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
)
from app.schemas.part_requests import PartRequestItemDecision
from app.schemas.part_returns import PartReturnItemCondition
from app.schemas.parts_reconciliation import ReconciliationDiscrepancyType
from app.schemas.stock import StockMovementType
from app.services.inventory_reports import InventoryReportsService
from app.services.part_consumptions import PartConsumptionService
from app.services.part_issues import PartIssueService
from app.services.part_requests import PartRequestService
from app.services.part_returns import PartReturnService
from app.services.parts_reconciliation import PartsReconciliationService
from tests.conftest import TEST_STAFF_PASSWORD

RUN_DB_INTEGRATION = os.getenv("RUN_DB_INTEGRATION_TESTS") == "1"

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not RUN_DB_INTEGRATION,
        reason="Set RUN_DB_INTEGRATION_TESTS=1 to run live PostgreSQL 17 M6-09 tests.",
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
def _isolated_pg17_m609_env() -> Iterator[dict[str, object]]:
    """Seed a full M6-02..M6-08 lifecycle on live PostgreSQL 17 and clean up cleanly."""
    _assert_postgres_17()
    factory = get_session_factory()
    tag = uuid.uuid4().hex[:8]

    created_user_ids: list[uuid.UUID] = []
    created_part_ids: list[uuid.UUID] = []
    customer_id = uuid.uuid4()
    sr_id = uuid.uuid4()
    job_id = uuid.uuid4()
    tech_id = uuid.uuid4()
    created_shop_here = False
    shop_id: uuid.UUID | None = None

    with factory() as session:
        role_repo = SqlAlchemyRoleRepository(session)
        for role_def in STANDARD_ROLE_DEFINITIONS:
            role_repo.ensure_role(role_def.role_name, role_def.description)

        user_repo = SqlAlchemyStaffUserRepository(session)
        pw_hash = hash_password(TEST_STAFF_PASSWORD)

        manager = user_repo.create(
            full_name=f"PG17 M609 Mgr {tag}",
            email=f"pg17.m609.mgr.{tag}@silverline.example.com",
            username=f"pg17.m609.mgr.{tag}",
            password_hash=pw_hash,
            phone="+94775000001",
            roles=[StaffRole.MANAGER],
            is_active=True,
        )
        tech_user = user_repo.create(
            full_name=f"PG17 M609 Tech {tag}",
            email=f"pg17.m609.tech.{tag}@silverline.example.com",
            username=f"pg17.m609.tech.{tag}",
            password_hash=pw_hash,
            phone="+94775000002",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        )
        desk_user = user_repo.create(
            full_name=f"PG17 M609 Desk {tag}",
            email=f"pg17.m609.desk.{tag}@silverline.example.com",
            username=f"pg17.m609.desk.{tag}",
            password_hash=pw_hash,
            phone="+94775000003",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        )
        created_user_ids.extend([manager.user_id, tech_user.user_id, desk_user.user_id])

        session.execute(
            insert(technician).values(
                technician_id=tech_id,
                user_id=tech_user.user_id,
                employee_code=f"R9-{tag[:6]}",
                employment_status="ACTIVE",
            )
        )
        session.execute(
            insert(customer).values(
                customer_id=customer_id,
                customer_code=f"R9-{tag[:8]}",
                full_name=f"PG17 M609 Cust {tag}",
                phone_primary="+94779994444",
            )
        )
        session.execute(
            insert(service_request).values(
                request_id=sr_id,
                request_number=f"SR-R9-{tag}",
                customer_id=customer_id,
                created_by_user_id=desk_user.user_id,
                service_category="MOBILE_REPAIR",
                request_channel="WALK_IN",
                reported_issue="M6-09 PG17 test",
                request_status="CONVERTED",
            )
        )
        now = datetime.now(UTC)
        session.execute(
            insert(service_job).values(
                job_id=job_id,
                job_number=f"JOB-R9-{tag}",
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

        part_repo = SqlAlchemyPartRepository(session)
        part_main = part_repo.create(
            sku=f"PG-R9A-{tag}",
            part_name="PG17 Main Report Part",
            unit_of_measure="PCS",
            reorder_level=Decimal("5.000"),
        )
        part_low = part_repo.create(
            sku=f"PG-R9B-{tag}",
            part_name="PG17 Low Stock Part",
            unit_of_measure="PCS",
            reorder_level=Decimal("10.000"),
        )
        created_part_ids.extend([part_main.part_id, part_low.part_id])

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
            part_id=part_main.part_id,
            stock_location_id=shop_id,
            quantity=Decimal("20.000"),
            performed_by_user_id=manager.user_id,
            reference_note=f"PG17 M609 opening {tag}",
        )
        bal_repo.record_opening_stock(
            part_id=part_low.part_id,
            stock_location_id=shop_id,
            quantity=Decimal("3.000"),
            performed_by_user_id=manager.user_id,
            reference_note=f"PG17 M609 low stock {tag}",
        )

        # Full issue(6) -> consume(2) -> return(1 GOOD + 1 DAMAGED) -> discrepancy(1 LOST)
        # SHOP balance = 20 - 6 + 1 = 15.000; Technician outstanding = 1.000
        req_svc = PartRequestService(SqlAlchemyPartRequestRepository(session))
        req = req_svc.create_part_request(
            actor=tech_user,
            job_id=job_id,
            items=[
                PartRequestItemDraft(part_id=part_main.part_id, requested_quantity=Decimal("6"))
            ],
        )
        approved = req_svc.review_part_request(
            actor=manager,
            part_request_id=req.part_request_id,
            decisions=[
                PartRequestItemDecisionDraft(
                    request_item_id=req.items[0].request_item_id,
                    decision=PartRequestItemDecision.APPROVE,
                    approved_quantity=Decimal("6"),
                )
            ],
        )
        issued = PartIssueService(SqlAlchemyPartIssueRepository(session)).issue_parts(
            actor=manager,
            part_request_id=approved.part_request_id,
            items=[
                PartIssueItemDraft(
                    request_item_id=approved.items[0].request_item_id,
                    issued_quantity=Decimal("6"),
                )
            ],
        )
        issue_item_id = issued.items[0].issue_item_id
        PartConsumptionService(SqlAlchemyPartConsumptionRepository(session)).record_consumption(
            actor=tech_user,
            issue_item_id=issue_item_id,
            consumed_quantity=Decimal("2.000"),
        )
        PartReturnService(SqlAlchemyPartReturnRepository(session)).record_return(
            actor=tech_user,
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
            SqlAlchemyPartsReconciliationRepository(session)
        ).record_discrepancy_adjustment(
            actor=manager,
            issue_item_id=issue_item_id,
            adjustment_quantity=Decimal("1.000"),
            discrepancy_type=ReconciliationDiscrepancyType.LOST,
            reason="PG17 lost unit for M6-09 test",
        )

    try:
        yield {
            "manager": manager,
            "tech_id": tech_id,
            "job_id": job_id,
            "part_main": part_main,
            "part_low": part_low,
            "shop_id": shop_id,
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
            cleanup.execute(
                delete(stock_movement).where(stock_movement.c.part_id.in_(created_part_ids))
            )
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
            cleanup.execute(
                delete(stock_balance).where(stock_balance.c.part_id.in_(created_part_ids))
            )
            if created_shop_here and shop_id is not None:
                cleanup.execute(
                    delete(stock_location).where(stock_location.c.stock_location_id == shop_id)
                )
            cleanup.execute(delete(part).where(part.c.part_id.in_(created_part_ids)))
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


def test_postgres17_m609_movement_ledger_and_inventory_reports_reconcile() -> None:
    """Verify PG 17 movement history, stock-by-location reconciliation, custody & low-stock."""
    with _isolated_pg17_m609_env() as env:
        with get_session_factory()() as session:
            svc = InventoryReportsService(
                SqlAlchemyInventoryReportsRepository(session),
                SqlAlchemyPartsReconciliationRepository(session),
            )
            mgr = env["manager"]
            part_main = env["part_main"]
            part_low = env["part_low"]

            # 1. Ledger contains all 6 movement events for part_main
            mvs, total = svc.list_stock_movements(
                actor=mgr,  # type: ignore[arg-type]
                part_id=part_main.part_id,  # type: ignore[attr-defined]
            )
            assert total == 6
            assert {m.movement_type for m in mvs} == {
                StockMovementType.RECEIPT,
                StockMovementType.ISSUE,
                StockMovementType.CONSUMPTION,
                StockMovementType.RETURN,
                StockMovementType.DAMAGE,
                StockMovementType.ADJUSTMENT,
            }

            # 2. Stock-by-location reconciles balance 15.000 == ledger net 15.000, custody 1.000
            loc_rows, loc_total = svc.get_stock_by_location_report(
                actor=mgr,  # type: ignore[arg-type]
                part_id=part_main.part_id,  # type: ignore[attr-defined]
            )
            assert loc_total == 1
            assert loc_rows[0].quantity_on_hand == Decimal("15.000")
            assert loc_rows[0].ledger_net_quantity == Decimal("15.000")
            assert loc_rows[0].reconciliation_delta == Decimal("0.000")
            assert loc_rows[0].is_balanced is True
            assert loc_rows[0].outstanding_custody_quantity == Decimal("1.000")

            # 3. Technician custody report reflects 1.000 outstanding
            custody = svc.get_technician_custody_report(
                actor=mgr,  # type: ignore[arg-type]
                technician_id=env["tech_id"],  # type: ignore[arg-type]
            )
            assert custody.total_technicians == 1
            assert custody.total_outstanding_quantity == Decimal("1.000")

            # 4. Low-stock report includes part_low (3.000 <= 10.000) and excludes part_main
            low_rows, _ = svc.get_low_stock_report(actor=mgr, page=1, page_size=100)  # type: ignore[arg-type]
            low_skus = {r.sku for r in low_rows}
            assert part_low.sku in low_skus  # type: ignore[attr-defined]
            assert part_main.sku not in low_skus  # type: ignore[attr-defined]
