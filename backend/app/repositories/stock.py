"""SQLAlchemy Core repositories for the common shop stock location, balances, and movements."""

import threading
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, and_, cast, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.domain import part, stock_balance, stock_location, stock_movement
from app.schemas.stock import StockAdjustmentDirection, StockLocationType, StockMovementType

_QTY_QUANTUM = Decimal("0.001")
MAX_STOCK_QUANTITY = Decimal("999999999.999")
_SINGLE_SHOP_LOCK_KEY = "serviceflow:stock_location:common_shop"
_SQLITE_LOCK_REGISTRY_GUARD = threading.Lock()
_SQLITE_ADVISORY_LOCKS: dict[str, threading.Lock] = {}


def _get_sqlite_lock(lock_key: str) -> threading.Lock:
    with _SQLITE_LOCK_REGISTRY_GUARD:
        lock = _SQLITE_ADVISORY_LOCKS.get(lock_key)
        if lock is None:
            lock = threading.Lock()
            _SQLITE_ADVISORY_LOCKS[lock_key] = lock
        return lock


@contextmanager
def _advisory_lock(db: Session, lock_key: str) -> Iterator[None]:
    """Serialize critical sections via 64-bit PG advisory xact lock (or local lock on SQLite)."""
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else None
    if dialect_name == "postgresql":
        db.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, cast(0, BigInteger))))
        )
        yield
        return

    if dialect_name == "sqlite":
        lock = _get_sqlite_lock(lock_key)
        with lock:
            yield
        return

    yield


def _quantize_qty(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(_QTY_QUANTUM)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _extract_integrity_details(exc: IntegrityError) -> tuple[str | None, str]:
    constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
    error_message = str(exc.orig) if exc.orig is not None else ""
    return constraint_name, error_message


@dataclass(frozen=True, slots=True)
class StockLocationRecord:
    """Read-only representation of the common shop stock location."""

    stock_location_id: uuid.UUID
    location_name: str
    location_type: StockLocationType
    is_active: bool


@dataclass(frozen=True, slots=True)
class StockBalanceRecord:
    """Read-only representation of a part's current stock balance at a stock location."""

    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    stock_location_id: uuid.UUID
    location_name: str
    location_type: StockLocationType
    quantity_on_hand: Decimal
    updated_at: datetime | None
    has_balance_record: bool


@dataclass(frozen=True, slots=True)
class StockMovementRecord:
    """Read-only representation of an append-only `stock_movement` ledger entry."""

    movement_id: uuid.UUID
    part_id: uuid.UUID
    from_location_id: uuid.UUID | None
    to_location_id: uuid.UUID | None
    performed_by_user_id: uuid.UUID
    movement_type: StockMovementType
    quantity: Decimal
    reference_note: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class StockMutationResult:
    """Result of an atomic stock balance and movement ledger transaction."""

    balance: StockBalanceRecord
    movement: StockMovementRecord
    previous_quantity: Decimal
    new_quantity: Decimal


def _to_location_record(row: Mapping[str, Any]) -> StockLocationRecord:
    raw_type = row["location_type"]
    if raw_type != StockLocationType.SHOP.value:
        raise BusinessRuleError(
            "Only the common SHOP stock location is supported.",
            code="INVALID_STOCK_LOCATION_TYPE",
        )
    return StockLocationRecord(
        stock_location_id=row["stock_location_id"],
        location_name=row["location_name"],
        location_type=StockLocationType.SHOP,
        is_active=row["is_active"],
    )


def _to_balance_record(row: Mapping[str, Any]) -> StockBalanceRecord:
    raw_type = row["location_type"]
    if raw_type != StockLocationType.SHOP.value:
        raise BusinessRuleError(
            "Only the common SHOP stock location is supported.",
            code="INVALID_STOCK_LOCATION_TYPE",
        )
    return StockBalanceRecord(
        part_id=row["part_id"],
        sku=row["sku"],
        part_name=row["part_name"],
        unit_of_measure=row["unit_of_measure"],
        stock_location_id=row["stock_location_id"],
        location_name=row["location_name"],
        location_type=StockLocationType.SHOP,
        quantity_on_hand=_quantize_qty(row["quantity_on_hand"]),
        updated_at=_ensure_utc(row["updated_at"]),
        has_balance_record=True,
    )


def _to_movement_record(row: Mapping[str, Any]) -> StockMovementRecord:
    created_at = _ensure_utc(row["created_at"]) or datetime.now(UTC)
    return StockMovementRecord(
        movement_id=row["movement_id"],
        part_id=row["part_id"],
        from_location_id=row["from_location_id"],
        to_location_id=row["to_location_id"],
        performed_by_user_id=row["performed_by_user_id"],
        movement_type=StockMovementType(row["movement_type"]),
        quantity=_quantize_qty(row["quantity"]),
        reference_note=row["reference_note"],
        created_at=created_at,
    )


def _raise_mapped_stock_integrity_error(
    exc: IntegrityError,
    *,
    is_opening: bool,
) -> None:
    """Translate PostgreSQL and SQLite IntegrityErrors into safe domain errors."""
    constraint_name, error_message = _extract_integrity_details(exc)

    if constraint_name == "pk_stock_balance" or (
        "UNIQUE constraint failed: stock_balance.part_id, stock_balance.stock_location_id"
        in error_message
    ):
        if is_opening:
            raise ConflictError(
                "Opening stock has already been recorded for this part and location.",
                code="DUPLICATE_OPENING_STOCK",
            ) from exc
        raise ConflictError(
            "Concurrent stock balance update detected. Please retry the adjustment.",
            code="STOCK_BALANCE_CONFLICT",
        ) from exc

    if constraint_name in {
        "fk_stock_balance_part_id_part",
        "fk_stock_movement_part_id_part",
    }:
        raise NotFoundError("Part does not exist.", code="PART_NOT_FOUND") from exc

    if constraint_name in {
        "fk_stock_balance_stock_location_id_stock_location",
        "fk_stock_movement_from_location_id_stock_location",
        "fk_stock_movement_to_location_id_stock_location",
    }:
        raise NotFoundError(
            "Stock location does not exist.",
            code="STOCK_LOCATION_NOT_FOUND",
        ) from exc

    if constraint_name == "fk_stock_movement_performed_by_user_id_app_user":
        raise NotFoundError(
            "Performing staff user does not exist.",
            code="USER_NOT_FOUND",
        ) from exc

    if "FOREIGN KEY constraint failed" in error_message:
        raise BusinessRuleError(
            "Referenced part, stock location, or user does not exist.",
            code="INVALID_STOCK_REFERENCE",
        ) from exc

    if (
        constraint_name == "ck_stock_balance_quantity_on_hand"
        or "ck_stock_balance_quantity_on_hand" in error_message
        or "quantity_on_hand >= 0" in error_message
    ):
        raise BusinessRuleError(
            "Insufficient stock balance for this adjustment decrease.",
            code="INSUFFICIENT_STOCK",
        ) from exc

    if (
        constraint_name == "ck_stock_movement_quantity"
        or "ck_stock_movement_quantity" in error_message
        or "CHECK constraint failed" in error_message
    ):
        raise BusinessRuleError(
            "Stock quantity must be valid and greater than zero.",
            code="INVALID_STOCK_QUANTITY",
        ) from exc

    raise exc


class SqlAlchemyStockLocationRepository:
    """SQLAlchemy repository for the single common `SHOP` stock location."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _base_location_select(self) -> Any:
        return select(
            stock_location.c.stock_location_id,
            stock_location.c.location_name,
            stock_location.c.location_type,
            stock_location.c.is_active,
        )

    def get_by_id(self, stock_location_id: uuid.UUID) -> StockLocationRecord | None:
        stmt = self._base_location_select().where(
            stock_location.c.stock_location_id == stock_location_id
        )
        row = self._db.execute(stmt).mappings().one_or_none()
        return _to_location_record(row) if row is not None else None

    def get_common_shop_location(self) -> StockLocationRecord | None:
        stmt = (
            self._base_location_select()
            .where(stock_location.c.location_type == StockLocationType.SHOP.value)
            .order_by(stock_location.c.stock_location_id.asc())
            .limit(1)
        )
        row = self._db.execute(stmt).mappings().one_or_none()
        return _to_location_record(row) if row is not None else None

    def get_by_name_ci(
        self,
        location_name: str,
        *,
        exclude_location_id: uuid.UUID | None = None,
    ) -> StockLocationRecord | None:
        normalized = location_name.strip().lower()
        stmt = self._base_location_select().where(
            stock_location.c.location_type == StockLocationType.SHOP.value,
            func.lower(stock_location.c.location_name) == normalized,
        )
        if exclude_location_id is not None:
            stmt = stmt.where(stock_location.c.stock_location_id != exclude_location_id)
        row = self._db.execute(stmt).mappings().first()
        return _to_location_record(row) if row is not None else None

    def create(
        self,
        *,
        location_name: str,
        audit_callback: Callable[[StockLocationRecord], None] | None = None,
    ) -> StockLocationRecord:
        """Create the single common SHOP stock location atomically with optional audit logging."""
        cleaned_name = location_name.strip()
        new_id = uuid.uuid4()
        try:
            with _advisory_lock(self._db, _SINGLE_SHOP_LOCK_KEY):
                existing_shop = self._db.execute(
                    select(stock_location.c.stock_location_id)
                    .where(stock_location.c.location_type == StockLocationType.SHOP.value)
                    .limit(1)
                ).scalar_one_or_none()
                if existing_shop is not None:
                    self._db.rollback()
                    raise ConflictError(
                        "A common shop stock location already exists.",
                        code="SHOP_LOCATION_ALREADY_EXISTS",
                    )

                if self.get_by_name_ci(cleaned_name) is not None:
                    self._db.rollback()
                    raise ConflictError(
                        "A stock location with this name already exists.",
                        code="DUPLICATE_STOCK_LOCATION_NAME",
                    )

                self._db.execute(
                    insert(stock_location).values(
                        stock_location_id=new_id,
                        location_name=cleaned_name,
                        location_type=StockLocationType.SHOP.value,
                        technician_id=None,
                        is_active=True,
                    )
                )
                self._db.flush()

                created = self.get_by_id(new_id)
                if created is None:
                    raise RuntimeError("Newly created stock location could not be reloaded.")

                if audit_callback is not None:
                    audit_callback(created)

                self._db.commit()
                return created
        except (ConflictError, BusinessRuleError, NotFoundError):
            self._db.rollback()
            raise
        except IntegrityError as exc:
            constraint_name, error_message = _extract_integrity_details(exc)
            self._db.rollback()
            if constraint_name == "uq_stock_location_name_ci":
                raise ConflictError(
                    "A stock location with this name already exists.",
                    code="DUPLICATE_STOCK_LOCATION_NAME",
                ) from exc
            if (
                constraint_name
                in {
                    "ck_stock_location_location_consistency",
                    "ck_stock_location_location_type",
                }
                or "CHECK constraint failed" in error_message
            ):
                raise BusinessRuleError(
                    "Invalid stock location configuration.",
                    code="INVALID_STOCK_LOCATION",
                ) from exc
            raise
        except Exception:
            self._db.rollback()
            raise

    def update(
        self,
        stock_location_id: uuid.UUID,
        values: Mapping[str, Any],
        *,
        audit_callback: Callable[[StockLocationRecord], None] | None = None,
    ) -> StockLocationRecord:
        """Update the common shop stock location atomically with optional audit logging."""
        allowed_fields = {"location_name", "is_active"}
        if not values or not set(values).issubset(allowed_fields):
            raise BusinessRuleError(
                "Invalid or empty stock location update.",
                code="INVALID_STOCK_LOCATION_UPDATE",
            )
        if values.get("is_active") is False:
            raise BusinessRuleError(
                "The common shop stock location cannot be deactivated.",
                code="COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED",
            )

        cleaned = dict(values)
        if "location_name" in cleaned:
            cleaned["location_name"] = cleaned["location_name"].strip()

        try:
            with _advisory_lock(self._db, _SINGLE_SHOP_LOCK_KEY):
                existing = self.get_by_id(stock_location_id)
                if existing is None:
                    self._db.rollback()
                    raise NotFoundError(
                        "Stock location does not exist.",
                        code="STOCK_LOCATION_NOT_FOUND",
                    )

                if (
                    "location_name" in cleaned
                    and self.get_by_name_ci(
                        cleaned["location_name"],
                        exclude_location_id=stock_location_id,
                    )
                    is not None
                ):
                    self._db.rollback()
                    raise ConflictError(
                        "A stock location with this name already exists.",
                        code="DUPLICATE_STOCK_LOCATION_NAME",
                    )

                self._db.execute(
                    update(stock_location)
                    .where(stock_location.c.stock_location_id == stock_location_id)
                    .values(**cleaned)
                )
                self._db.flush()

                updated = self.get_by_id(stock_location_id)
                if updated is None:
                    self._db.rollback()
                    raise NotFoundError(
                        "Stock location does not exist.",
                        code="STOCK_LOCATION_NOT_FOUND",
                    )

                if audit_callback is not None:
                    audit_callback(updated)

                self._db.commit()
                return updated
        except (ConflictError, BusinessRuleError, NotFoundError):
            self._db.rollback()
            raise
        except IntegrityError as exc:
            constraint_name, _error_message = _extract_integrity_details(exc)
            self._db.rollback()
            if constraint_name == "uq_stock_location_name_ci":
                raise ConflictError(
                    "A stock location with this name already exists.",
                    code="DUPLICATE_STOCK_LOCATION_NAME",
                ) from exc
            raise
        except Exception:
            self._db.rollback()
            raise

    def _build_location_filters(
        self,
        *,
        is_active: bool | None,
        search: str | None,
    ) -> list[Any]:
        filters: list[Any] = [stock_location.c.location_type == StockLocationType.SHOP.value]
        if is_active is not None:
            filters.append(stock_location.c.is_active.is_(is_active))
        if search:
            term = f"%{search.strip()}%"
            filters.append(stock_location.c.location_name.ilike(term))
        return filters

    def list_locations(
        self,
        *,
        is_active: bool | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[StockLocationRecord]:
        stmt = self._base_location_select().where(
            *self._build_location_filters(is_active=is_active, search=search)
        )
        stmt = (
            stmt.order_by(
                stock_location.c.location_name.asc(),
                stock_location.c.stock_location_id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_to_location_record(row) for row in rows]

    def count_locations(
        self,
        *,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> int:
        stmt = select(func.count(stock_location.c.stock_location_id)).where(
            *self._build_location_filters(is_active=is_active, search=search)
        )
        return int(self._db.execute(stmt).scalar_one())


class SqlAlchemyStockBalanceRepository:
    """SQLAlchemy repository for atomic `stock_balance` and `stock_movement` operations."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _base_balance_select(self) -> Any:
        return select(
            stock_balance.c.part_id,
            part.c.sku,
            part.c.part_name,
            part.c.unit_of_measure,
            stock_balance.c.stock_location_id,
            stock_location.c.location_name,
            stock_location.c.location_type,
            stock_balance.c.quantity_on_hand,
            stock_balance.c.updated_at,
        ).select_from(
            stock_balance.join(
                part,
                stock_balance.c.part_id == part.c.part_id,
            ).join(
                stock_location,
                stock_balance.c.stock_location_id == stock_location.c.stock_location_id,
            )
        )

    def get_balance(
        self,
        part_id: uuid.UUID,
        stock_location_id: uuid.UUID,
    ) -> StockBalanceRecord | None:
        stmt = self._base_balance_select().where(
            stock_balance.c.part_id == part_id,
            stock_balance.c.stock_location_id == stock_location_id,
            stock_location.c.location_type == StockLocationType.SHOP.value,
        )
        row = self._db.execute(stmt).mappings().one_or_none()
        return _to_balance_record(row) if row is not None else None

    def _build_balance_filters(
        self,
        *,
        part_id: uuid.UUID | None,
        stock_location_id: uuid.UUID | None,
        non_zero_only: bool,
    ) -> list[Any]:
        filters: list[Any] = [stock_location.c.location_type == StockLocationType.SHOP.value]
        if part_id is not None:
            filters.append(stock_balance.c.part_id == part_id)
        if stock_location_id is not None:
            filters.append(stock_balance.c.stock_location_id == stock_location_id)
        if non_zero_only:
            filters.append(stock_balance.c.quantity_on_hand > Decimal("0"))
        return filters

    def list_balances(
        self,
        *,
        part_id: uuid.UUID | None = None,
        stock_location_id: uuid.UUID | None = None,
        non_zero_only: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> list[StockBalanceRecord]:
        stmt = self._base_balance_select().where(
            *self._build_balance_filters(
                part_id=part_id,
                stock_location_id=stock_location_id,
                non_zero_only=non_zero_only,
            )
        )
        stmt = (
            stmt.order_by(
                part.c.sku.asc(),
                stock_location.c.location_name.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_to_balance_record(row) for row in rows]

    def count_balances(
        self,
        *,
        part_id: uuid.UUID | None = None,
        stock_location_id: uuid.UUID | None = None,
        non_zero_only: bool = False,
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(
                stock_balance.join(
                    part,
                    stock_balance.c.part_id == part.c.part_id,
                ).join(
                    stock_location,
                    stock_balance.c.stock_location_id == stock_location.c.stock_location_id,
                )
            )
            .where(
                *self._build_balance_filters(
                    part_id=part_id,
                    stock_location_id=stock_location_id,
                    non_zero_only=non_zero_only,
                )
            )
        )
        return int(self._db.execute(stmt).scalar_one())

    def _insert_movement_row(
        self,
        *,
        part_id: uuid.UUID,
        from_location_id: uuid.UUID | None,
        to_location_id: uuid.UUID | None,
        performed_by_user_id: uuid.UUID,
        movement_type: StockMovementType,
        quantity: Decimal,
        reference_note: str | None,
        created_at: datetime,
    ) -> StockMovementRecord:
        movement_id = uuid.uuid4()
        stmt = (
            insert(stock_movement)
            .values(
                movement_id=movement_id,
                part_id=part_id,
                from_location_id=from_location_id,
                to_location_id=to_location_id,
                performed_by_user_id=performed_by_user_id,
                movement_type=movement_type.value,
                quantity=quantity,
                reference_note=reference_note,
                created_at=created_at,
            )
            .returning(stock_movement)
        )
        row = self._db.execute(stmt).mappings().one()
        return _to_movement_record(row)

    def _lock_and_validate_part_and_location(
        self,
        *,
        part_id: uuid.UUID,
        stock_location_id: uuid.UUID,
        require_active_part: bool,
        inactive_part_message: str,
        inactive_location_message: str,
        invalid_location_type_message: str,
    ) -> None:
        """Lock part and stock_location rows with FOR SHARE to prevent TOCTOU races."""
        part_row = (
            self._db.execute(
                select(part.c.is_active).where(part.c.part_id == part_id).with_for_update(read=True)
            )
            .mappings()
            .one_or_none()
        )
        if part_row is None:
            self._db.rollback()
            raise NotFoundError("Part does not exist.", code="PART_NOT_FOUND")
        if require_active_part and not part_row["is_active"]:
            self._db.rollback()
            raise BusinessRuleError(inactive_part_message, code="PART_INACTIVE")

        loc_row = (
            self._db.execute(
                select(stock_location.c.location_type, stock_location.c.is_active)
                .where(stock_location.c.stock_location_id == stock_location_id)
                .with_for_update(read=True)
            )
            .mappings()
            .one_or_none()
        )
        if loc_row is None:
            self._db.rollback()
            raise NotFoundError(
                "Stock location does not exist.",
                code="STOCK_LOCATION_NOT_FOUND",
            )
        if loc_row["location_type"] != StockLocationType.SHOP.value:
            self._db.rollback()
            raise BusinessRuleError(
                invalid_location_type_message,
                code="INVALID_STOCK_LOCATION_TYPE",
            )
        if not loc_row["is_active"]:
            self._db.rollback()
            raise BusinessRuleError(
                inactive_location_message,
                code="STOCK_LOCATION_INACTIVE",
            )

    def record_opening_stock(
        self,
        *,
        part_id: uuid.UUID,
        stock_location_id: uuid.UUID,
        quantity: Decimal,
        performed_by_user_id: uuid.UUID,
        reference_note: str,
        audit_callback: Callable[[StockMutationResult], None] | None = None,
    ) -> StockMutationResult:
        """Atomically create an opening stock balance, RECEIPT movement, and audit record."""
        qty = _quantize_qty(quantity)
        if qty <= Decimal("0"):
            raise BusinessRuleError(
                "Opening stock quantity must be greater than zero.",
                code="INVALID_STOCK_QUANTITY",
            )
        if qty > MAX_STOCK_QUANTITY:
            raise BusinessRuleError(
                "Opening stock quantity exceeds maximum supported precision.",
                code="STOCK_BALANCE_OVERFLOW",
            )

        now = datetime.now(UTC)
        try:
            # Lock order: part (FOR SHARE) -> stock_location (FOR SHARE) -> stock_balance.
            self._lock_and_validate_part_and_location(
                part_id=part_id,
                stock_location_id=stock_location_id,
                require_active_part=True,
                inactive_part_message="Cannot record opening stock for an inactive part.",
                inactive_location_message=(
                    "Cannot record opening stock at an inactive stock location."
                ),
                invalid_location_type_message=(
                    "Opening stock can only be recorded for the common SHOP location."
                ),
            )

            existing_balance = (
                self._db.execute(
                    select(stock_balance.c.quantity_on_hand)
                    .where(
                        stock_balance.c.part_id == part_id,
                        stock_balance.c.stock_location_id == stock_location_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if existing_balance is not None:
                self._db.rollback()
                raise ConflictError(
                    "Opening stock has already been recorded for this part and location.",
                    code="DUPLICATE_OPENING_STOCK",
                )

            existing_movement = self._db.execute(
                select(stock_movement.c.movement_id)
                .where(
                    stock_movement.c.part_id == part_id,
                    or_(
                        stock_movement.c.to_location_id == stock_location_id,
                        stock_movement.c.from_location_id == stock_location_id,
                    ),
                )
                .limit(1)
            ).scalar_one_or_none()
            if existing_movement is not None:
                self._db.rollback()
                raise ConflictError(
                    "Opening stock cannot be entered because stock movements already exist for "
                    "this part and location.",
                    code="DUPLICATE_OPENING_STOCK",
                )

            self._db.execute(
                insert(stock_balance).values(
                    part_id=part_id,
                    stock_location_id=stock_location_id,
                    quantity_on_hand=qty,
                    updated_at=now,
                )
            )
            movement = self._insert_movement_row(
                part_id=part_id,
                from_location_id=None,
                to_location_id=stock_location_id,
                performed_by_user_id=performed_by_user_id,
                movement_type=StockMovementType.RECEIPT,
                quantity=qty,
                reference_note=reference_note,
                created_at=now,
            )
            self._db.flush()

            balance = self.get_balance(part_id, stock_location_id)
            if balance is None:
                raise RuntimeError("Newly created stock balance could not be reloaded.")

            result = StockMutationResult(
                balance=balance,
                movement=movement,
                previous_quantity=Decimal("0.000"),
                new_quantity=qty,
            )
            if audit_callback is not None:
                audit_callback(result)

            self._db.commit()
            return result
        except (ConflictError, BusinessRuleError, NotFoundError):
            self._db.rollback()
            raise
        except IntegrityError as exc:
            self._db.rollback()
            _raise_mapped_stock_integrity_error(exc, is_opening=True)
            raise  # unreachable
        except Exception:
            self._db.rollback()
            raise

    def record_adjustment(
        self,
        *,
        part_id: uuid.UUID,
        stock_location_id: uuid.UUID,
        direction: StockAdjustmentDirection,
        quantity: Decimal,
        performed_by_user_id: uuid.UUID,
        reference_note: str,
        reference_code: str | None = None,
        audit_callback: Callable[[StockMutationResult], None] | None = None,
    ) -> StockMutationResult:
        """Atomically apply an adjustment to an existing balance, ledger row, and audit record."""
        qty = _quantize_qty(quantity)
        if qty <= Decimal("0"):
            raise BusinessRuleError(
                "Adjustment quantity must be greater than zero.",
                code="INVALID_STOCK_QUANTITY",
            )

        now = datetime.now(UTC)
        try:
            # Lock order: part (FOR SHARE) -> stock_location (FOR SHARE)
            # -> stock_balance (FOR UPDATE) -> optional reference_code advisory lock.
            self._lock_and_validate_part_and_location(
                part_id=part_id,
                stock_location_id=stock_location_id,
                require_active_part=(direction is StockAdjustmentDirection.INCREASE),
                inactive_part_message="Cannot increase stock for an inactive part.",
                inactive_location_message="Cannot adjust stock at an inactive stock location.",
                invalid_location_type_message=(
                    "Stock adjustments can only be recorded for the common SHOP location."
                ),
            )

            existing_row = (
                self._db.execute(
                    select(stock_balance.c.quantity_on_hand)
                    .where(
                        stock_balance.c.part_id == part_id,
                        stock_balance.c.stock_location_id == stock_location_id,
                    )
                    .with_for_update()
                )
                .mappings()
                .one_or_none()
            )
            if existing_row is None:
                self._db.rollback()
                raise BusinessRuleError(
                    "Opening stock must be recorded before performing a stock adjustment.",
                    code="OPENING_STOCK_REQUIRED",
                )

            normalized_ref = reference_code.strip().upper() if reference_code is not None else None
            lock_cm = (
                _advisory_lock(self._db, f"serviceflow:stock_adj_ref:{normalized_ref}")
                if normalized_ref is not None
                else None
            )
            with lock_cm if lock_cm is not None else nullcontext():
                if normalized_ref is not None:
                    escaped_ref = (
                        normalized_ref.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                    )
                    ref_prefix = f"[ref:{escaped_ref.lower()}]%"
                    duplicate_ref = self._db.execute(
                        select(stock_movement.c.movement_id)
                        .where(
                            stock_movement.c.movement_type == StockMovementType.ADJUSTMENT.value,
                            func.lower(stock_movement.c.reference_note).like(
                                ref_prefix,
                                escape="\\",
                            ),
                        )
                        .limit(1)
                    ).scalar_one_or_none()
                    if duplicate_ref is not None:
                        self._db.rollback()
                        raise ConflictError(
                            "A stock adjustment with this reference code has already been "
                            "recorded.",
                            code="DUPLICATE_STOCK_ADJUSTMENT",
                        )

                previous_qty = _quantize_qty(existing_row["quantity_on_hand"])

                if direction is StockAdjustmentDirection.INCREASE:
                    new_qty = _quantize_qty(previous_qty + qty)
                    if new_qty > MAX_STOCK_QUANTITY:
                        self._db.rollback()
                        raise BusinessRuleError(
                            "Resulting stock balance exceeds maximum supported quantity.",
                            code="STOCK_BALANCE_OVERFLOW",
                        )
                    from_loc = None
                    to_loc = stock_location_id
                else:
                    if previous_qty < qty:
                        self._db.rollback()
                        raise BusinessRuleError(
                            "Insufficient stock balance for this adjustment decrease.",
                            code="INSUFFICIENT_STOCK",
                        )
                    new_qty = _quantize_qty(previous_qty - qty)
                    from_loc = stock_location_id
                    to_loc = None

                update_result = self._db.execute(
                    update(stock_balance)
                    .where(
                        stock_balance.c.part_id == part_id,
                        stock_balance.c.stock_location_id == stock_location_id,
                        stock_balance.c.quantity_on_hand == previous_qty,
                    )
                    .values(quantity_on_hand=new_qty, updated_at=now)
                )
                if update_result.rowcount != 1:
                    self._db.rollback()
                    raise ConflictError(
                        "Concurrent stock balance update detected. Please retry the adjustment.",
                        code="STOCK_BALANCE_CONFLICT",
                    )
                movement = self._insert_movement_row(
                    part_id=part_id,
                    from_location_id=from_loc,
                    to_location_id=to_loc,
                    performed_by_user_id=performed_by_user_id,
                    movement_type=StockMovementType.ADJUSTMENT,
                    quantity=qty,
                    reference_note=reference_note,
                    created_at=now,
                )
                self._db.flush()

                balance = self.get_balance(part_id, stock_location_id)
                if balance is None:
                    raise RuntimeError("Updated stock balance could not be reloaded.")

                result = StockMutationResult(
                    balance=balance,
                    movement=movement,
                    previous_quantity=previous_qty,
                    new_quantity=new_qty,
                )
                if audit_callback is not None:
                    audit_callback(result)

                self._db.commit()
                return result
        except (ConflictError, BusinessRuleError, NotFoundError):
            self._db.rollback()
            raise
        except IntegrityError as exc:
            self._db.rollback()
            _raise_mapped_stock_integrity_error(exc, is_opening=False)
            raise  # unreachable
        except Exception:
            self._db.rollback()
            raise

    def _build_movement_filters(
        self,
        *,
        part_id: uuid.UUID | None,
        stock_location_id: uuid.UUID | None,
        movement_types: Sequence[StockMovementType] | None,
    ) -> list[Any]:
        filters: list[Any] = []
        if part_id is not None:
            filters.append(stock_movement.c.part_id == part_id)
        if stock_location_id is not None:
            filters.append(
                or_(
                    stock_movement.c.from_location_id == stock_location_id,
                    stock_movement.c.to_location_id == stock_location_id,
                )
            )
        if movement_types:
            filters.append(stock_movement.c.movement_type.in_([mt.value for mt in movement_types]))
        return filters

    def list_movements(
        self,
        *,
        part_id: uuid.UUID | None = None,
        stock_location_id: uuid.UUID | None = None,
        movement_types: Sequence[StockMovementType] | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[StockMovementRecord]:
        stmt = select(stock_movement)
        filters = self._build_movement_filters(
            part_id=part_id,
            stock_location_id=stock_location_id,
            movement_types=movement_types,
        )
        if filters:
            stmt = stmt.where(*filters)
        stmt = (
            stmt.order_by(
                stock_movement.c.created_at.desc(),
                stock_movement.c.movement_id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_to_movement_record(row) for row in rows]

    def count_movements(
        self,
        *,
        part_id: uuid.UUID | None = None,
        stock_location_id: uuid.UUID | None = None,
        movement_types: Sequence[StockMovementType] | None = None,
    ) -> int:
        stmt = select(func.count()).select_from(stock_movement)
        filters = self._build_movement_filters(
            part_id=part_id,
            stock_location_id=stock_location_id,
            movement_types=movement_types,
        )
        if filters:
            stmt = stmt.where(*filters)
        return int(self._db.execute(stmt).scalar_one())

    def calculate_ledger_net_quantity(
        self,
        part_id: uuid.UUID,
        stock_location_id: uuid.UUID,
    ) -> Decimal:
        """Compute net stock quantity for (part_id, stock_location_id) from `stock_movement`."""
        incoming = self._db.execute(
            select(func.coalesce(func.sum(stock_movement.c.quantity), Decimal("0"))).where(
                and_(
                    stock_movement.c.part_id == part_id,
                    stock_movement.c.to_location_id == stock_location_id,
                )
            )
        ).scalar_one()
        outgoing = self._db.execute(
            select(func.coalesce(func.sum(stock_movement.c.quantity), Decimal("0"))).where(
                and_(
                    stock_movement.c.part_id == part_id,
                    stock_movement.c.from_location_id == stock_location_id,
                )
            )
        ).scalar_one()
        return _quantize_qty(Decimal(incoming) - Decimal(outgoing))
