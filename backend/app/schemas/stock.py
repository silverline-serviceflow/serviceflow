"""Pydantic v2 schemas for single common shop stock location, balances, and adjustments (M6-02)."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StockLocationType(StrEnum):
    """Supported stock location type for the confirmed single common shop stock design."""

    SHOP = "SHOP"


class StockAdjustmentDirection(StrEnum):
    """Direction of a Manager-authorized stock adjustment."""

    INCREASE = "INCREASE"
    DECREASE = "DECREASE"


class StockMovementType(StrEnum):
    """Approved stock movement types aligned with ck_stock_movement_movement_type."""

    RECEIPT = "RECEIPT"
    ISSUE = "ISSUE"
    CONSUMPTION = "CONSUMPTION"
    RETURN = "RETURN"
    TRANSFER = "TRANSFER"
    DAMAGE = "DAMAGE"
    ADJUSTMENT = "ADJUSTMENT"


def _reject_control_characters(value: str, field_label: str) -> None:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field_label} must not contain control characters.")


class CreateStockLocationRequest(BaseModel):
    """Payload for creating the single common SHOP stock location."""

    model_config = ConfigDict(extra="forbid")

    location_name: str = Field(..., min_length=2, max_length=100)
    location_type: StockLocationType = StockLocationType.SHOP

    @field_validator("location_name")
    @classmethod
    def validate_location_name(cls, value: str) -> str:
        _reject_control_characters(value, "Location name")
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Location name must contain at least 2 characters.")
        return cleaned


class UpdateStockLocationRequest(BaseModel):
    """Payload for updating the common stock location's name or active status."""

    model_config = ConfigDict(extra="forbid")

    location_name: str | None = Field(default=None, min_length=2, max_length=100)
    is_active: bool | None = None

    @field_validator("location_name")
    @classmethod
    def validate_location_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        _reject_control_characters(value, "Location name")
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Location name must contain at least 2 characters.")
        return cleaned

    @model_validator(mode="after")
    def validate_non_nullable_fields(self) -> "UpdateStockLocationRequest":
        for field in ("location_name", "is_active"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")
        return self


class StockLocationResponse(BaseModel):
    """Public representation of the common shop stock location."""

    model_config = ConfigDict(from_attributes=True)

    stock_location_id: UUID
    location_name: str
    location_type: StockLocationType
    is_active: bool


class StockBalanceResponse(BaseModel):
    """Current stock balance for a part at the common shop stock location."""

    model_config = ConfigDict(from_attributes=True)

    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    stock_location_id: UUID
    location_name: str
    location_type: StockLocationType
    quantity_on_hand: Decimal
    updated_at: datetime | None
    has_balance_record: bool


class OpeningStockRequest(BaseModel):
    """Payload for recording initial opening stock for a part at the common shop location."""

    model_config = ConfigDict(extra="forbid")

    part_id: UUID
    stock_location_id: UUID
    quantity: Decimal = Field(
        ...,
        gt=Decimal("0"),
        max_digits=12,
        decimal_places=3,
    )
    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= Decimal("0"):
            raise ValueError("Quantity must be greater than zero.")
        return value

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        _reject_control_characters(value, "Reason")
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least 3 characters.")
        return cleaned


class StockAdjustmentRequest(BaseModel):
    """Payload for recording a Manager-authorized stock increase or decrease."""

    model_config = ConfigDict(extra="forbid")

    part_id: UUID
    stock_location_id: UUID
    direction: StockAdjustmentDirection
    quantity: Decimal = Field(
        ...,
        gt=Decimal("0"),
        max_digits=12,
        decimal_places=3,
    )
    reason: str = Field(..., min_length=3, max_length=500)
    reference_code: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("quantity")
    @classmethod
    def validate_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= Decimal("0"):
            raise ValueError("Quantity must be greater than zero.")
        return value

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        _reject_control_characters(value, "Reason")
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Reason must contain at least 3 characters.")
        if cleaned.upper().startswith("[REF:"):
            raise ValueError("Reason must not start with the reserved '[REF:' prefix.")
        return cleaned

    @field_validator("reference_code")
    @classmethod
    def validate_reference_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        _reject_control_characters(value, "Reference code")
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("Reference code cannot be empty.")
        if "[" in cleaned or "]" in cleaned:
            raise ValueError("Reference code must not contain '[' or ']' characters.")
        return cleaned


class StockMovementResponse(BaseModel):
    """Public representation of an append-only stock movement ledger entry."""

    model_config = ConfigDict(from_attributes=True)

    movement_id: UUID
    part_id: UUID
    from_location_id: UUID | None
    to_location_id: UUID | None
    performed_by_user_id: UUID
    movement_type: StockMovementType
    quantity: Decimal
    reference_note: str | None
    created_at: datetime


class StockMutationResponse(BaseModel):
    """Atomic result of an opening-stock entry or stock adjustment."""

    model_config = ConfigDict(from_attributes=True)

    balance: StockBalanceResponse
    movement: StockMovementResponse
    previous_quantity: Decimal
    new_quantity: Decimal
