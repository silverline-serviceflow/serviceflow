"""Business logic for the common shop stock location, balances, opening stock, and adjustments."""

import logging
from collections.abc import Mapping
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.core.rbac import Permission, has_all_permissions
from app.repositories.parts import SqlAlchemyPartRepository
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.repositories.stock import (
    SqlAlchemyStockBalanceRepository,
    SqlAlchemyStockLocationRepository,
    StockBalanceRecord,
    StockLocationRecord,
    StockMovementRecord,
    StockMutationResult,
)
from app.schemas.stock import StockAdjustmentDirection, StockMovementType

logger = logging.getLogger(__name__)


def _has_control_characters(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _validate_location_name(location_name: str) -> str:
    """Validate and normalize a shop location name consistently across API and service layers."""
    if not isinstance(location_name, str):
        raise BusinessRuleError(
            "Location name must be a string.",
            code="INVALID_STOCK_LOCATION_NAME",
        )
    if _has_control_characters(location_name):
        raise BusinessRuleError(
            "Location name must not contain control characters.",
            code="INVALID_STOCK_LOCATION_NAME",
        )
    cleaned = location_name.strip()
    if len(cleaned) < 2 or len(cleaned) > 100:
        raise BusinessRuleError(
            "Location name must be between 2 and 100 characters.",
            code="INVALID_STOCK_LOCATION_NAME",
        )
    return cleaned


def _validate_reason(reason: str, *, reject_ref_prefix: bool = False) -> str:
    """Validate and normalize an opening-stock or adjustment reason."""
    if not isinstance(reason, str):
        raise BusinessRuleError(
            "Reason must be a string.",
            code="INVALID_ADJUSTMENT_REASON",
        )
    if _has_control_characters(reason):
        raise BusinessRuleError(
            "Reason must not contain control characters.",
            code="INVALID_ADJUSTMENT_REASON",
        )
    cleaned = reason.strip()
    if len(cleaned) < 3 or len(cleaned) > 500:
        raise BusinessRuleError(
            "Reason must be between 3 and 500 characters.",
            code="INVALID_ADJUSTMENT_REASON",
        )
    if reject_ref_prefix and cleaned.upper().startswith("[REF:"):
        raise BusinessRuleError(
            "Adjustment reason must not start with the reserved '[REF:' prefix.",
            code="INVALID_ADJUSTMENT_REASON",
        )
    return cleaned


def _validate_reference_code(reference_code: str | None) -> str | None:
    """Validate and normalize an optional adjustment reference code."""
    if reference_code is None:
        return None
    if not isinstance(reference_code, str) or _has_control_characters(reference_code):
        raise BusinessRuleError(
            "Reference code is invalid.",
            code="INVALID_REFERENCE_CODE",
        )
    cleaned = reference_code.strip().upper()
    if not cleaned or len(cleaned) > 100 or "[" in cleaned or "]" in cleaned:
        raise BusinessRuleError(
            "Reference code is invalid.",
            code="INVALID_REFERENCE_CODE",
        )
    return cleaned


def _require_stock_manager(actor: StaffUserRecord) -> None:
    """Enforce Manager-only stock authorization at the service layer."""
    if not actor.is_active or not has_all_permissions(actor.roles, (Permission.STOCK_ADJUST,)):
        raise ForbiddenError(
            "Only authorized managers can access or modify stock.",
            code="INSUFFICIENT_PERMISSIONS",
        )


class StockLocationService:
    """Business operations for the single common SHOP stock location."""

    def __init__(
        self,
        location_repo: SqlAlchemyStockLocationRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._location_repo = location_repo
        self._audit_repo = audit_repo

    def create_shop_location(
        self,
        *,
        actor: StaffUserRecord,
        location_name: str,
        client_ip: str | None = None,
    ) -> StockLocationRecord:
        """Create the single common SHOP stock location (Manager only)."""
        _require_stock_manager(actor)
        cleaned_name = _validate_location_name(location_name)

        def _record_audit(created: StockLocationRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="STOCK_LOCATION_CREATED",
                    entity_type="stock_location",
                    entity_id=created.stock_location_id,
                    new_values={
                        "location_name": created.location_name,
                        "location_type": created.location_type.value,
                        "is_active": created.is_active,
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        created = self._location_repo.create(
            location_name=cleaned_name,
            audit_callback=_record_audit,
        )
        logger.info(
            "Common shop stock location created: location_id=%s actor_user_id=%s",
            created.stock_location_id,
            actor.user_id,
        )
        return created

    def get_common_shop_location(self, *, actor: StaffUserRecord) -> StockLocationRecord:
        """Retrieve the single common SHOP stock location (Manager only)."""
        _require_stock_manager(actor)
        record = self._location_repo.get_common_shop_location()
        if record is None:
            raise NotFoundError(
                "Common shop stock location has not been created.",
                code="STOCK_LOCATION_NOT_FOUND",
            )
        return record

    def get_location(
        self,
        *,
        actor: StaffUserRecord,
        stock_location_id: UUID,
    ) -> StockLocationRecord:
        """Retrieve a stock location by ID (Manager only)."""
        _require_stock_manager(actor)
        record = self._location_repo.get_by_id(stock_location_id)
        if record is None:
            raise NotFoundError(
                "Stock location does not exist.",
                code="STOCK_LOCATION_NOT_FOUND",
            )
        return record

    def list_locations(
        self,
        *,
        actor: StaffUserRecord,
        is_active: bool | None = None,
        search: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[StockLocationRecord], int]:
        """Return filtered stock locations and total matching count (Manager only)."""
        _require_stock_manager(actor)
        offset = (page - 1) * page_size
        records = self._location_repo.list_locations(
            is_active=is_active,
            search=search,
            limit=page_size,
            offset=offset,
        )
        total = self._location_repo.count_locations(
            is_active=is_active,
            search=search,
        )
        return records, total

    def update_location(
        self,
        *,
        actor: StaffUserRecord,
        stock_location_id: UUID,
        values: Mapping[str, Any],
        client_ip: str | None = None,
    ) -> StockLocationRecord:
        """Update the common shop stock location's name or active status (Manager only)."""
        _require_stock_manager(actor)
        if not values:
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="INVALID_STOCK_LOCATION_UPDATE",
            )

        previous = self.get_location(actor=actor, stock_location_id=stock_location_id)

        if values.get("is_active") is False:
            raise BusinessRuleError(
                "The common shop stock location cannot be deactivated.",
                code="COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED",
            )

        effective_values: dict[str, Any] = {}
        if "location_name" in values:
            cleaned_name = _validate_location_name(values["location_name"])
            if cleaned_name != previous.location_name:
                effective_values["location_name"] = cleaned_name
        if "is_active" in values and values["is_active"] != previous.is_active:
            effective_values["is_active"] = values["is_active"]

        # Skip redundant DB updates and avoid noisy audit entries for no-op PATCH payloads.
        if not effective_values:
            return previous

        def _record_audit(updated: StockLocationRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="STOCK_LOCATION_UPDATED",
                    entity_type="stock_location",
                    entity_id=updated.stock_location_id,
                    old_values={
                        "location_name": previous.location_name,
                        "is_active": previous.is_active,
                    },
                    new_values={
                        "location_name": updated.location_name,
                        "is_active": updated.is_active,
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        return self._location_repo.update(
            stock_location_id,
            effective_values,
            audit_callback=_record_audit,
        )


class StockBalanceService:
    """Business operations for stock balance lookups, opening stock, and stock adjustments."""

    def __init__(
        self,
        balance_repo: SqlAlchemyStockBalanceRepository,
        location_repo: SqlAlchemyStockLocationRepository,
        part_repo: SqlAlchemyPartRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._balance_repo = balance_repo
        self._location_repo = location_repo
        self._part_repo = part_repo
        self._audit_repo = audit_repo

    def lookup_balance(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID,
        stock_location_id: UUID,
    ) -> StockBalanceRecord:
        """Look up stock balance for a validated part and stock location (Manager only)."""
        _require_stock_manager(actor)

        part_record = self._part_repo.get_by_id(part_id)
        if part_record is None:
            raise NotFoundError(
                "Part does not exist.",
                code="PART_NOT_FOUND",
            )

        location_record = self._location_repo.get_by_id(stock_location_id)
        if location_record is None:
            raise NotFoundError(
                "Stock location does not exist.",
                code="STOCK_LOCATION_NOT_FOUND",
            )

        existing = self._balance_repo.get_balance(part_id, stock_location_id)
        if existing is not None:
            return existing

        return StockBalanceRecord(
            part_id=part_record.part_id,
            sku=part_record.sku,
            part_name=part_record.part_name,
            unit_of_measure=part_record.unit_of_measure,
            stock_location_id=location_record.stock_location_id,
            location_name=location_record.location_name,
            location_type=location_record.location_type,
            quantity_on_hand=Decimal("0.000"),
            updated_at=None,
            has_balance_record=False,
        )

    def list_balances(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID | None = None,
        stock_location_id: UUID | None = None,
        non_zero_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[StockBalanceRecord], int]:
        """Return filtered stock balances and total count (Manager only)."""
        _require_stock_manager(actor)
        offset = (page - 1) * page_size
        records = self._balance_repo.list_balances(
            part_id=part_id,
            stock_location_id=stock_location_id,
            non_zero_only=non_zero_only,
            limit=page_size,
            offset=offset,
        )
        total = self._balance_repo.count_balances(
            part_id=part_id,
            stock_location_id=stock_location_id,
            non_zero_only=non_zero_only,
        )
        return records, total

    def record_opening_stock(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID,
        stock_location_id: UUID,
        quantity: Decimal,
        reason: str,
        client_ip: str | None = None,
    ) -> StockMutationResult:
        """Record initial opening stock for a part at the common shop location (Manager only)."""
        _require_stock_manager(actor)
        cleaned_reason = _validate_reason(reason)
        reference_note = f"OPENING_STOCK: {cleaned_reason}"

        def _record_audit(result: StockMutationResult) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="OPENING_STOCK_RECORDED",
                    entity_type="stock_movement",
                    entity_id=result.movement.movement_id,
                    old_values={"quantity_on_hand": str(result.previous_quantity)},
                    new_values={
                        "part_id": str(part_id),
                        "stock_location_id": str(stock_location_id),
                        "quantity_on_hand": str(result.new_quantity),
                        "quantity_delta": str(result.movement.quantity),
                        "movement_type": result.movement.movement_type.value,
                        "reason": cleaned_reason,
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        result = self._balance_repo.record_opening_stock(
            part_id=part_id,
            stock_location_id=stock_location_id,
            quantity=quantity,
            performed_by_user_id=actor.user_id,
            reference_note=reference_note,
            audit_callback=_record_audit,
        )
        logger.info(
            "Opening stock recorded: part_id=%s location_id=%s qty=%s actor_user_id=%s",
            part_id,
            stock_location_id,
            result.movement.quantity,
            actor.user_id,
        )
        return result

    def record_adjustment(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID,
        stock_location_id: UUID,
        direction: StockAdjustmentDirection,
        quantity: Decimal,
        reason: str,
        reference_code: str | None = None,
        client_ip: str | None = None,
    ) -> StockMutationResult:
        """Record a Manager-authorized stock adjustment against an existing opening balance."""
        _require_stock_manager(actor)
        cleaned_reason = _validate_reason(reason, reject_ref_prefix=True)
        normalized_ref = _validate_reference_code(reference_code)

        reference_note = (
            f"[REF:{normalized_ref}] {cleaned_reason}"
            if normalized_ref is not None
            else cleaned_reason
        )

        def _record_audit(result: StockMutationResult) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="STOCK_ADJUSTED",
                    entity_type="stock_movement",
                    entity_id=result.movement.movement_id,
                    old_values={"quantity_on_hand": str(result.previous_quantity)},
                    new_values={
                        "part_id": str(part_id),
                        "stock_location_id": str(stock_location_id),
                        "direction": direction.value,
                        "quantity_on_hand": str(result.new_quantity),
                        "quantity_delta": str(result.movement.quantity),
                        "movement_type": result.movement.movement_type.value,
                        "reason": cleaned_reason,
                        "reference_code": normalized_ref,
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        result = self._balance_repo.record_adjustment(
            part_id=part_id,
            stock_location_id=stock_location_id,
            direction=direction,
            quantity=quantity,
            performed_by_user_id=actor.user_id,
            reference_note=reference_note,
            reference_code=normalized_ref,
            audit_callback=_record_audit,
        )
        logger.info(
            "Stock adjusted: part_id=%s location_id=%s direction=%s qty=%s actor_user_id=%s",
            part_id,
            stock_location_id,
            direction.value,
            result.movement.quantity,
            actor.user_id,
        )
        return result

    def list_adjustment_history(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID | None = None,
        stock_location_id: UUID | None = None,
        movement_type: StockMovementType | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[StockMovementRecord], int]:
        """List opening-stock (RECEIPT) and stock adjustment (ADJUSTMENT) ledger records."""
        _require_stock_manager(actor)
        allowed_types = (StockMovementType.RECEIPT, StockMovementType.ADJUSTMENT)
        if movement_type is not None:
            if movement_type not in allowed_types:
                raise BusinessRuleError(
                    "Movement type filter must be RECEIPT or ADJUSTMENT.",
                    code="INVALID_MOVEMENT_TYPE_FILTER",
                )
            selected_types: tuple[StockMovementType, ...] = (movement_type,)
        else:
            selected_types = allowed_types

        offset = (page - 1) * page_size
        records = self._balance_repo.list_movements(
            part_id=part_id,
            stock_location_id=stock_location_id,
            movement_types=selected_types,
            limit=page_size,
            offset=offset,
        )
        total = self._balance_repo.count_movements(
            part_id=part_id,
            stock_location_id=stock_location_id,
            movement_types=selected_types,
        )
        return records, total

    def reconcile_balance(
        self,
        *,
        actor: StaffUserRecord,
        part_id: UUID,
        stock_location_id: UUID,
    ) -> tuple[Decimal, Decimal]:
        """Compare stored stock balance against net sum of stock movements (Manager only)."""
        balance = self.lookup_balance(
            actor=actor,
            part_id=part_id,
            stock_location_id=stock_location_id,
        )
        ledger_net = self._balance_repo.calculate_ledger_net_quantity(
            part_id=part_id,
            stock_location_id=stock_location_id,
        )
        return balance.quantity_on_hand, ledger_net
