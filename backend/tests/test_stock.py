"""Repository and service tests for remediated M6-02 single-location stock management."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole
from app.core.security import hash_password
from app.db.base import Base
from app.models import domain  # noqa: F401
from app.models.domain import stock_balance, stock_location, stock_movement
from app.repositories.parts import SqlAlchemyPartRepository
from app.repositories.sqlalchemy_security import (
    SqlAlchemyAuditLogRepository,
    SqlAlchemyRoleRepository,
    SqlAlchemyStaffUserRepository,
)
from app.repositories.staff_users import StaffUserRecord
from app.repositories.stock import (
    MAX_STOCK_QUANTITY,
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
)
from app.schemas.stock import StockAdjustmentDirection, StockLocationType, StockMovementType
from app.services.stock import StockBalanceService, StockLocationService
from tests.conftest import TEST_STAFF_PASSWORD


@pytest.fixture()
def db_session() -> Iterator[Session]:
    """Create an isolated SQLite database with foreign keys enabled."""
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
        dbapi_connection.create_function(
            "gen_random_uuid",
            0,
            lambda: uuid.uuid4().hex,
        )

    Base.metadata.create_all(engine)
    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    try:
        with factory() as session:
            yield session
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture()
def seeded_users(db_session: Session) -> dict[str, StaffUserRecord]:
    """Seed standard roles and staff users across all three approved roles."""
    role_repo = SqlAlchemyRoleRepository(db_session)
    for role_def in STANDARD_ROLE_DEFINITIONS:
        role_repo.ensure_role(role_def.role_name, role_def.description)

    user_repo = SqlAlchemyStaffUserRepository(db_session)
    pw_hash = hash_password(TEST_STAFF_PASSWORD)

    return {
        "manager": user_repo.create(
            full_name="Amal Perera",
            email="manager@silverline.example.com",
            username="manager.user",
            password_hash=pw_hash,
            phone="+94770000001",
            roles=[StaffRole.MANAGER],
            is_active=True,
        ),
        "inactive_manager": user_repo.create(
            full_name="Former Manager",
            email="former.mgr@silverline.example.com",
            username="former.mgr",
            password_hash=pw_hash,
            phone=None,
            roles=[StaffRole.MANAGER],
            is_active=False,
        ),
        "technician": user_repo.create(
            full_name="Kasun Silva",
            email="kasun@silverline.example.com",
            username="kasun.tech",
            password_hash=pw_hash,
            phone="+94770000002",
            roles=[StaffRole.TECHNICIAN],
            is_active=True,
        ),
        "front_desk": user_repo.create(
            full_name="Nimali Fernando",
            email="desk@silverline.example.com",
            username="desk.user",
            password_hash=pw_hash,
            phone="+94770000003",
            roles=[StaffRole.FRONT_DESK],
            is_active=True,
        ),
    }


@pytest.fixture()
def part_repo(db_session: Session) -> SqlAlchemyPartRepository:
    return SqlAlchemyPartRepository(db_session)


@pytest.fixture()
def location_repo(db_session: Session) -> SqlAlchemyStockLocationRepository:
    return SqlAlchemyStockLocationRepository(db_session)


@pytest.fixture()
def balance_repo(db_session: Session) -> SqlAlchemyStockBalanceRepository:
    return SqlAlchemyStockBalanceRepository(db_session)


@pytest.fixture()
def audit_repo(db_session: Session) -> SqlAlchemyAuditLogRepository:
    return SqlAlchemyAuditLogRepository(db_session)


@pytest.fixture()
def location_service(
    location_repo: SqlAlchemyStockLocationRepository,
    audit_repo: SqlAlchemyAuditLogRepository,
) -> StockLocationService:
    return StockLocationService(location_repo=location_repo, audit_repo=audit_repo)


@pytest.fixture()
def balance_service(
    balance_repo: SqlAlchemyStockBalanceRepository,
    location_repo: SqlAlchemyStockLocationRepository,
    part_repo: SqlAlchemyPartRepository,
    audit_repo: SqlAlchemyAuditLogRepository,
) -> StockBalanceService:
    return StockBalanceService(
        balance_repo=balance_repo,
        location_repo=location_repo,
        part_repo=part_repo,
        audit_repo=audit_repo,
    )


class TestSingleCommonShopLocation:
    def test_create_retrieve_update_and_single_location_enforcement(
        self,
        location_service: StockLocationService,
        audit_repo: SqlAlchemyAuditLogRepository,
        seeded_users: dict[str, StaffUserRecord],
    ) -> None:
        manager = seeded_users["manager"]

        with pytest.raises(NotFoundError) as not_yet:
            location_service.get_common_shop_location(actor=manager)
        assert not_yet.value.code == "STOCK_LOCATION_NOT_FOUND"

        shop = location_service.create_shop_location(
            actor=manager,
            location_name="  Main Shop Store  ",
        )
        assert shop.location_name == "Main Shop Store"
        assert shop.location_type is StockLocationType.SHOP
        assert shop.is_active is True

        fetched = location_service.get_common_shop_location(actor=manager)
        assert fetched.stock_location_id == shop.stock_location_id

        # Second shop location creation must be rejected under the single-location rule.
        with pytest.raises(ConflictError) as dup_shop:
            location_service.create_shop_location(
                actor=manager,
                location_name="Secondary Warehouse",
            )
        assert dup_shop.value.code == "SHOP_LOCATION_ALREADY_EXISTS"

        # No-op update does NOT create an extra audit record.
        audits_before = len(audit_repo.list_entries(entity_type="stock_location"))
        assert audits_before == 1

        unchanged = location_service.update_location(
            actor=manager,
            stock_location_id=shop.stock_location_id,
            values={"location_name": "  Main Shop Store  ", "is_active": True},
        )
        assert unchanged == shop
        assert len(audit_repo.list_entries(entity_type="stock_location")) == 1

        # Real rename writes exactly one update audit record.
        renamed = location_service.update_location(
            actor=manager,
            stock_location_id=shop.stock_location_id,
            values={"location_name": "Silverline Main Store"},
        )
        assert renamed.location_name == "Silverline Main Store"
        assert len(audit_repo.list_entries(entity_type="stock_location")) == 2

    def test_common_shop_location_cannot_be_deactivated_at_zero_or_positive_stock(
        self,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
    ) -> None:
        manager = seeded_users["manager"]
        part = part_repo.create(
            sku="DEACT-001",
            part_name="Power IC",
            unit_of_measure="EACH",
            reorder_level=Decimal("1.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        # Deactivation must be rejected even before any stock exists (zero balance).
        with pytest.raises(BusinessRuleError) as zero_before_open:
            location_service.update_location(
                actor=manager,
                stock_location_id=shop.stock_location_id,
                values={"is_active": False},
            )
        assert zero_before_open.value.code == "COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED"

        # Record positive stock and confirm deactivation is still rejected.
        balance_service.record_opening_stock(
            actor=manager,
            part_id=part.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("3.000"),
            reason="Initial store stock",
        )
        with pytest.raises(BusinessRuleError) as positive_bal:
            location_service.update_location(
                actor=manager,
                stock_location_id=shop.stock_location_id,
                values={"is_active": False},
            )
        assert positive_bal.value.code == "COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED"

        # Drain balance to 0.000; deactivation must STILL be rejected.
        balance_service.record_adjustment(
            actor=manager,
            part_id=part.part_id,
            stock_location_id=shop.stock_location_id,
            direction=StockAdjustmentDirection.DECREASE,
            quantity=Decimal("3.000"),
            reason="Drained balance to zero",
        )
        with pytest.raises(BusinessRuleError) as zero_after_drain:
            location_service.update_location(
                actor=manager,
                stock_location_id=shop.stock_location_id,
                values={"location_name": "Should Not Rename", "is_active": False},
            )
        assert zero_after_drain.value.code == "COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED"

        # Location remains active and normal non-deactivating updates succeed.
        still_active = location_service.get_common_shop_location(actor=manager)
        assert still_active.is_active is True
        assert still_active.location_name == "Main Shop"

        renamed = location_service.update_location(
            actor=manager,
            stock_location_id=shop.stock_location_id,
            values={"location_name": "Active Common Shop", "is_active": True},
        )
        assert renamed.location_name == "Active Common Shop"
        assert renamed.is_active is True

    @pytest.mark.parametrize(
        "bad_name",
        [
            "",
            "   ",
            "A",
            " A ",
            "X" * 101,
            "Main\nShop",
            "Main\tShop",
            "Main\x7fShop",
        ],
    )
    def test_service_layer_validates_location_name_on_create_and_update(
        self,
        location_service: StockLocationService,
        seeded_users: dict[str, StaffUserRecord],
        bad_name: str,
    ) -> None:
        manager = seeded_users["manager"]

        with pytest.raises(BusinessRuleError) as create_err:
            location_service.create_shop_location(actor=manager, location_name=bad_name)
        assert create_err.value.code == "INVALID_STOCK_LOCATION_NAME"

        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")
        with pytest.raises(BusinessRuleError) as update_err:
            location_service.update_location(
                actor=manager,
                stock_location_id=shop.stock_location_id,
                values={"location_name": bad_name},
            )
        assert update_err.value.code == "INVALID_STOCK_LOCATION_NAME"

    def test_service_layer_validates_reason_and_reference_code_directly(
        self,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
    ) -> None:
        manager = seeded_users["manager"]
        part = part_repo.create(
            sku="VAL-SVC-01",
            part_name="Antenna Cable",
            unit_of_measure="EACH",
            reorder_level=Decimal("1.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        for bad_reason in ("  ", "ab", "R" * 501, "Valid\nLine"):
            with pytest.raises(BusinessRuleError) as open_err:
                balance_service.record_opening_stock(
                    actor=manager,
                    part_id=part.part_id,
                    stock_location_id=shop.stock_location_id,
                    quantity=Decimal("1.000"),
                    reason=bad_reason,
                )
            assert open_err.value.code == "INVALID_ADJUSTMENT_REASON"

        balance_service.record_opening_stock(
            actor=manager,
            part_id=part.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("5.000"),
            reason="Opening stock count",
        )

        for bad_ref in ("   ", "R" * 101, "BAD[REF]", "BAD\nREF"):
            with pytest.raises(BusinessRuleError) as ref_err:
                balance_service.record_adjustment(
                    actor=manager,
                    part_id=part.part_id,
                    stock_location_id=shop.stock_location_id,
                    direction=StockAdjustmentDirection.INCREASE,
                    quantity=Decimal("1.000"),
                    reason="Valid adjustment reason",
                    reference_code=bad_ref,
                )
            assert ref_err.value.code == "INVALID_REFERENCE_CODE"


class TestServiceLayerAuthorization:
    @pytest.mark.parametrize("actor_key", ["technician", "front_desk", "inactive_manager"])
    def test_non_manager_and_inactive_users_rejected_at_service_layer(
        self,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
        actor_key: str,
    ) -> None:
        manager = seeded_users["manager"]
        unauthorized = seeded_users[actor_key]

        part = part_repo.create(
            sku="SVC-AUTH-01",
            part_name="Flex Cable",
            unit_of_measure="EACH",
            reorder_level=Decimal("2.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")
        balance_service.record_opening_stock(
            actor=manager,
            part_id=part.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("5.000"),
            reason="Initial count",
        )

        with pytest.raises(ForbiddenError):
            location_service.create_shop_location(actor=unauthorized, location_name="Nope")
        with pytest.raises(ForbiddenError):
            location_service.get_common_shop_location(actor=unauthorized)
        with pytest.raises(ForbiddenError):
            location_service.get_location(
                actor=unauthorized,
                stock_location_id=shop.stock_location_id,
            )
        with pytest.raises(ForbiddenError):
            location_service.list_locations(actor=unauthorized)
        with pytest.raises(ForbiddenError):
            location_service.update_location(
                actor=unauthorized,
                stock_location_id=shop.stock_location_id,
                values={"location_name": "Hacked"},
            )
        with pytest.raises(ForbiddenError):
            balance_service.lookup_balance(
                actor=unauthorized,
                part_id=part.part_id,
                stock_location_id=shop.stock_location_id,
            )
        with pytest.raises(ForbiddenError):
            balance_service.list_balances(actor=unauthorized)
        with pytest.raises(ForbiddenError):
            balance_service.record_opening_stock(
                actor=unauthorized,
                part_id=part.part_id,
                stock_location_id=shop.stock_location_id,
                quantity=Decimal("1.000"),
                reason="Unauthorized opening",
            )
        with pytest.raises(ForbiddenError):
            balance_service.record_adjustment(
                actor=unauthorized,
                part_id=part.part_id,
                stock_location_id=shop.stock_location_id,
                direction=StockAdjustmentDirection.INCREASE,
                quantity=Decimal("1.000"),
                reason="Unauthorized adjustment",
            )
        with pytest.raises(ForbiddenError):
            balance_service.list_adjustment_history(actor=unauthorized)


class TestStockBalanceAtomicityAndConstraints:
    def test_adjustment_requires_existing_opening_stock(
        self,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_repo: SqlAlchemyStockBalanceRepository,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
    ) -> None:
        manager = seeded_users["manager"]
        part = part_repo.create(
            sku="OPEN-REQ-01",
            part_name="Screen Glass",
            unit_of_measure="EACH",
            reorder_level=Decimal("3.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        for direction in (StockAdjustmentDirection.INCREASE, StockAdjustmentDirection.DECREASE):
            with pytest.raises(BusinessRuleError) as exc_info:
                balance_service.record_adjustment(
                    actor=manager,
                    part_id=part.part_id,
                    stock_location_id=shop.stock_location_id,
                    direction=direction,
                    quantity=Decimal("2.000"),
                    reason="Attempt without opening balance",
                )
            assert exc_info.value.code == "OPENING_STOCK_REQUIRED"

        assert balance_repo.get_balance(part.part_id, shop.stock_location_id) is None

    def test_composite_pk_nonnegative_check_and_fk_error_mapping(
        self,
        db_session: Session,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_repo: SqlAlchemyStockBalanceRepository,
        seeded_users: dict[str, StaffUserRecord],
    ) -> None:
        manager = seeded_users["manager"]
        created_part = part_repo.create(
            sku="SCR-100",
            part_name="LCD Display",
            unit_of_measure="EACH",
            reorder_level=Decimal("3.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        db_session.execute(
            insert(stock_balance).values(
                part_id=created_part.part_id,
                stock_location_id=shop.stock_location_id,
                quantity_on_hand=Decimal("5.000"),
                updated_at=datetime.now(UTC),
            )
        )
        db_session.commit()

        with pytest.raises(IntegrityError):
            db_session.execute(
                insert(stock_balance).values(
                    part_id=created_part.part_id,
                    stock_location_id=shop.stock_location_id,
                    quantity_on_hand=Decimal("2.000"),
                    updated_at=datetime.now(UTC),
                )
            )
            db_session.commit()
        db_session.rollback()

        part2 = part_repo.create(
            sku="BAT-100",
            part_name="Phone Battery",
            unit_of_measure="EACH",
            reorder_level=Decimal("2.000"),
        )
        with pytest.raises(IntegrityError):
            db_session.execute(
                insert(stock_balance).values(
                    part_id=part2.part_id,
                    stock_location_id=shop.stock_location_id,
                    quantity_on_hand=Decimal("-0.001"),
                    updated_at=datetime.now(UTC),
                )
            )
            db_session.commit()
        db_session.rollback()

        # Missing part_id is caught cleanly inside the locked transaction.
        with pytest.raises(NotFoundError) as missing_part_err:
            balance_repo.record_opening_stock(
                part_id=uuid.uuid4(),
                stock_location_id=shop.stock_location_id,
                quantity=Decimal("1.000"),
                performed_by_user_id=manager.user_id,
                reference_note="OPENING_STOCK: missing part check",
            )
        assert missing_part_err.value.code == "PART_NOT_FOUND"

        # Invalid performed_by_user_id exercises FK IntegrityError mapping cleanly.
        with pytest.raises(BusinessRuleError) as fk_err:
            balance_repo.record_opening_stock(
                part_id=part2.part_id,
                stock_location_id=shop.stock_location_id,
                quantity=Decimal("1.000"),
                performed_by_user_id=uuid.uuid4(),
                reference_note="OPENING_STOCK: missing user fk check",
            )
        assert fk_err.value.code == "INVALID_STOCK_REFERENCE"

    def test_opening_stock_rollback_on_movement_or_audit_failure(
        self,
        db_session: Session,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_repo: SqlAlchemyStockBalanceRepository,
        audit_repo: SqlAlchemyAuditLogRepository,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        manager = seeded_users["manager"]
        created_part = part_repo.create(
            sku="CBL-001",
            part_name="Coaxial Cable",
            unit_of_measure="METER",
            reorder_level=Decimal("10.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        # 1. Movement failure rolls back stock_balance and writes no audit log.
        def _fail_movement(**_kwargs: object) -> None:
            raise RuntimeError("Simulated movement insert failure")

        with monkeypatch.context() as ctx:
            ctx.setattr(balance_repo, "_insert_movement_row", _fail_movement)
            with pytest.raises(RuntimeError, match="Simulated movement insert failure"):
                balance_service.record_opening_stock(
                    actor=manager,
                    part_id=created_part.part_id,
                    stock_location_id=shop.stock_location_id,
                    quantity=Decimal("25.500"),
                    reason="Initial opening count",
                )

        assert balance_repo.get_balance(created_part.part_id, shop.stock_location_id) is None
        assert (
            db_session.execute(select(func.count()).select_from(stock_movement)).scalar_one() == 0
        )
        assert audit_repo.list_entries(entity_type="stock_movement") == []

        # 2. Audit failure rolls back BOTH stock_balance AND stock_movement atomically.
        def _fail_audit(**_kwargs: object) -> None:
            raise RuntimeError("Simulated audit write failure")

        with monkeypatch.context() as ctx:
            ctx.setattr(audit_repo, "record", _fail_audit)
            with pytest.raises(RuntimeError, match="Simulated audit write failure"):
                balance_service.record_opening_stock(
                    actor=manager,
                    part_id=created_part.part_id,
                    stock_location_id=shop.stock_location_id,
                    quantity=Decimal("25.500"),
                    reason="Initial opening count",
                )

        assert balance_repo.get_balance(created_part.part_id, shop.stock_location_id) is None
        assert (
            db_session.execute(select(func.count()).select_from(stock_movement)).scalar_one() == 0
        )

    def test_adjustment_rollback_on_audit_failure_preserves_previous_balance(
        self,
        db_session: Session,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        audit_repo: SqlAlchemyAuditLogRepository,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        manager = seeded_users["manager"]
        created_part = part_repo.create(
            sku="LNB-001",
            part_name="DTV LNB Unit",
            unit_of_measure="EACH",
            reorder_level=Decimal("5.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        balance_service.record_opening_stock(
            actor=manager,
            part_id=created_part.part_id,
            stock_location_id=shop.stock_location_id,
            quantity=Decimal("10.000"),
            reason="Initial store stock",
        )

        def _fail_audit(**_kwargs: object) -> None:
            raise RuntimeError("Simulated audit DB crash")

        monkeypatch.setattr(audit_repo, "record", _fail_audit)

        with pytest.raises(RuntimeError, match="Simulated audit DB crash"):
            balance_service.record_adjustment(
                actor=manager,
                part_id=created_part.part_id,
                stock_location_id=shop.stock_location_id,
                direction=StockAdjustmentDirection.DECREASE,
                quantity=Decimal("4.000"),
                reason="Damaged during shelf move",
            )

        balance = balance_service.lookup_balance(
            actor=manager,
            part_id=created_part.part_id,
            stock_location_id=shop.stock_location_id,
        )
        assert balance.quantity_on_hand == Decimal("10.000")
        assert (
            db_session.execute(select(func.count()).select_from(stock_movement)).scalar_one() == 1
        )

    def test_snapshot_reloaded_before_commit_and_reconciliation_boundaries(
        self,
        db_session: Session,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_repo: SqlAlchemyStockBalanceRepository,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        manager = seeded_users["manager"]
        created_part = part_repo.create(
            sku="SIM-001",
            part_name="4G Router SIM Tray",
            unit_of_measure="EACH",
            reorder_level=Decimal("1.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        # Verify balance reload happens BEFORE commit for snapshot consistency.
        events_order: list[str] = []
        orig_get_balance = balance_repo.get_balance
        orig_commit = db_session.commit

        def _spy_get_balance(*args: object, **kwargs: object):
            events_order.append("get_balance")
            return orig_get_balance(*args, **kwargs)  # type: ignore[arg-type]

        def _spy_commit() -> None:
            events_order.append("commit")
            orig_commit()

        with monkeypatch.context() as ctx:
            ctx.setattr(balance_repo, "get_balance", _spy_get_balance)
            ctx.setattr(db_session, "commit", _spy_commit)
            r1 = balance_service.record_opening_stock(
                actor=manager,
                part_id=created_part.part_id,
                stock_location_id=shop.stock_location_id,
                quantity=Decimal("0.001"),
                reason="Minimal boundary opening stock",
            )
            assert r1.new_quantity == r1.balance.quantity_on_hand == Decimal("0.001")
            assert r1.movement.movement_type is StockMovementType.RECEIPT
            assert events_order == ["get_balance", "commit"]

        # Exact drain to 0.000 and LIKE wildcard safety (DRAIN_001 vs DRAIN-001).
        r2 = balance_service.record_adjustment(
            actor=manager,
            part_id=created_part.part_id,
            stock_location_id=shop.stock_location_id,
            direction=StockAdjustmentDirection.DECREASE,
            quantity=Decimal("0.001"),
            reason="Exact zero drain check",
            reference_code="DRAIN_001",
        )
        assert r2.new_quantity == r2.balance.quantity_on_hand == Decimal("0.000")

        r3 = balance_service.record_adjustment(
            actor=manager,
            part_id=created_part.part_id,
            stock_location_id=shop.stock_location_id,
            direction=StockAdjustmentDirection.INCREASE,
            quantity=MAX_STOCK_QUANTITY,
            reason="Max numeric boundary test",
            reference_code="DRAIN-001",
        )
        assert r3.new_quantity == r3.balance.quantity_on_hand == MAX_STOCK_QUANTITY

        with pytest.raises(BusinessRuleError) as overflow:
            balance_service.record_adjustment(
                actor=manager,
                part_id=created_part.part_id,
                stock_location_id=shop.stock_location_id,
                direction=StockAdjustmentDirection.INCREASE,
                quantity=Decimal("0.001"),
                reason="Overflow attempt",
            )
        assert overflow.value.code == "STOCK_BALANCE_OVERFLOW"

        # Reference-prefix forging rejected at service layer too.
        with pytest.raises(BusinessRuleError) as ref_forge:
            balance_service.record_adjustment(
                actor=manager,
                part_id=created_part.part_id,
                stock_location_id=shop.stock_location_id,
                direction=StockAdjustmentDirection.DECREASE,
                quantity=Decimal("1.000"),
                reason="[ref:FORGED] attempting prefix injection",
            )
        assert ref_forge.value.code == "INVALID_ADJUSTMENT_REASON"

        stored_qty, ledger_net = balance_service.reconcile_balance(
            actor=manager,
            part_id=created_part.part_id,
            stock_location_id=shop.stock_location_id,
        )
        assert stored_qty == ledger_net == MAX_STOCK_QUANTITY

    def test_legacy_non_shop_location_rejected_defensively(
        self,
        db_session: Session,
        location_service: StockLocationService,
        seeded_users: dict[str, StaffUserRecord],
    ) -> None:
        """If a non-SHOP location row exists in DB, M6-02 rejects using it."""
        manager = seeded_users["manager"]
        tech_user = seeded_users["technician"]
        tech_id = uuid.uuid4()
        custody_loc_id = uuid.uuid4()
        db_session.execute(
            insert(domain.technician).values(
                technician_id=tech_id,
                user_id=tech_user.user_id,
                employee_code="LEG-001",
                employment_status="ACTIVE",
            )
        )
        db_session.execute(
            insert(stock_location).values(
                stock_location_id=custody_loc_id,
                technician_id=tech_id,
                location_name="Legacy Custody",
                location_type="TECHNICIAN_CUSTODY",
                is_active=True,
            )
        )
        db_session.commit()

        with pytest.raises(BusinessRuleError) as exc_info:
            location_service.get_location(actor=manager, stock_location_id=custody_loc_id)
        assert exc_info.value.code == "INVALID_STOCK_LOCATION_TYPE"

    def test_part_deactivation_checked_under_for_share_lock_inside_transaction(
        self,
        db_session: Session,
        part_repo: SqlAlchemyPartRepository,
        location_service: StockLocationService,
        balance_repo: SqlAlchemyStockBalanceRepository,
        balance_service: StockBalanceService,
        seeded_users: dict[str, StaffUserRecord],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Verify part.is_active is checked via FOR SHARE inside the write transaction."""
        from sqlalchemy.dialects import postgresql

        manager = seeded_users["manager"]
        created_part = part_repo.create(
            sku="LOCK-PART-01",
            part_name="RF Filter",
            unit_of_measure="EACH",
            reorder_level=Decimal("1.000"),
        )
        shop = location_service.create_shop_location(actor=manager, location_name="Main Shop")

        compiled_pg_sql: list[str] = []
        orig_execute = db_session.execute

        def _capture_execute(stmt, *args, **kwargs):
            try:
                compiled_pg_sql.append(str(stmt.compile(dialect=postgresql.dialect())))
            except Exception:
                pass
            return orig_execute(stmt, *args, **kwargs)

        with monkeypatch.context() as ctx:
            ctx.setattr(db_session, "execute", _capture_execute)
            balance_service.record_opening_stock(
                actor=manager,
                part_id=created_part.part_id,
                stock_location_id=shop.stock_location_id,
                quantity=Decimal("5.000"),
                reason="Initial opening balance",
            )

        # Confirm PostgreSQL compilation uses FOR SHARE on part and stock_location.
        assert any("FROM part" in sql and "FOR SHARE" in sql for sql in compiled_pg_sql)
        assert any("FROM stock_location" in sql and "FOR SHARE" in sql for sql in compiled_pg_sql)
        assert any("FROM stock_balance" in sql and "FOR UPDATE" in sql for sql in compiled_pg_sql)

        # Deactivate the part and confirm INCREASE is rejected inside the locked repo transaction.
        part_repo.update(created_part.part_id, {"is_active": False})
        with pytest.raises(BusinessRuleError) as inactive_inc:
            balance_repo.record_adjustment(
                part_id=created_part.part_id,
                stock_location_id=shop.stock_location_id,
                direction=StockAdjustmentDirection.INCREASE,
                quantity=Decimal("1.000"),
                performed_by_user_id=manager.user_id,
                reference_note="Attempt increase after deactivation",
            )
        assert inactive_inc.value.code == "PART_INACTIVE"
