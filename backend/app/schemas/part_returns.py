"""Pydantic v2 schemas for M6-07 unused and damaged parts returns."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.stock import StockMovementType

MAX_RETURN_ITEMS = 100
MAX_RETURN_QUANTITY = Decimal("999999999.999")
MAX_RETURN_NOTE_LENGTH = 500
MAX_REFERENCE_CODE_LENGTH = 100


class PartReturnItemCondition(StrEnum):
    """Approved condition values aligned with ck_part_return_item_item_condition."""

    GOOD = "GOOD"
    DAMAGED = "DAMAGED"
    DEFECTIVE = "DEFECTIVE"


def _reject_control_characters(value: str, field_label: str) -> None:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field_label} must not contain control characters.")


class CreatePartReturnItemInput(BaseModel):
    """Single issued line item being returned with quantity and condition."""

    model_config = ConfigDict(extra="forbid")

    issue_item_id: UUID
    returned_quantity: Decimal = Field(
        ...,
        gt=Decimal("0"),
        le=MAX_RETURN_QUANTITY,
        max_digits=12,
        decimal_places=3,
    )
    item_condition: PartReturnItemCondition
    notes: str | None = Field(default=None, max_length=MAX_RETURN_NOTE_LENGTH)

    @field_validator("returned_quantity", mode="before")
    @classmethod
    def reject_boolean_quantity(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Returned quantity must be a valid decimal number.")
        return value

    @field_validator("returned_quantity")
    @classmethod
    def validate_returned_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= Decimal("0"):
            raise ValueError("Returned quantity must be greater than zero.")
        return value

    @field_validator("notes")
    @classmethod
    def validate_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        _reject_control_characters(value, "Return item notes")
        cleaned = value.strip()
        return cleaned or None


class CreatePartReturnRequest(BaseModel):
    """Technician payload to return unused, damaged, or defective issued parts (M6-07)."""

    model_config = ConfigDict(extra="forbid")

    part_issue_id: UUID
    received_by_user_id: UUID | None = Field(
        default=None,
        description=(
            "Optional active Manager user ID receiving the returned parts. "
            "Defaults to the active issuing Manager from part_issue when omitted."
        ),
    )
    items: list[CreatePartReturnItemInput] = Field(
        ...,
        min_length=1,
        max_length=MAX_RETURN_ITEMS,
    )
    notes: str | None = Field(default=None, max_length=MAX_RETURN_NOTE_LENGTH)
    reference_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_REFERENCE_CODE_LENGTH,
    )

    @field_validator("notes")
    @classmethod
    def validate_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        _reject_control_characters(value, "Return notes")
        cleaned = value.strip()
        if cleaned.upper().startswith("[REF:"):
            raise ValueError("Return notes must not start with the reserved '[REF:' prefix.")
        return cleaned or None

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

    @model_validator(mode="after")
    def validate_unique_issue_item_condition_pairs(self) -> "CreatePartReturnRequest":
        seen_pairs: set[tuple[UUID, PartReturnItemCondition]] = set()
        for item in self.items:
            key = (item.issue_item_id, item.item_condition)
            if key in seen_pairs:
                raise ValueError(
                    "Duplicate (issue_item_id, item_condition) entries are not allowed "
                    "within the same return."
                )
            seen_pairs.add(key)
        return self


class PartReturnItemResponse(BaseModel):
    """Persisted part_return_item line with condition, movement, and accountability totals."""

    model_config = ConfigDict(from_attributes=True)

    return_item_id: UUID
    part_return_id: UUID
    issue_item_id: UUID
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    returned_quantity: Decimal
    item_condition: PartReturnItemCondition
    restocked_to_shop: bool
    movement_id: UUID | None
    movement_type: StockMovementType | None
    shop_balance_after: Decimal | None
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal
    notes: str | None


class PartReturnResponse(BaseModel):
    """Persisted part_return header with job, returning technician, receiver, and items."""

    model_config = ConfigDict(from_attributes=True)

    part_return_id: UUID
    part_issue_id: UUID
    part_request_id: UUID
    job_id: UUID
    job_number: str
    job_status: str
    returned_by_technician_id: UUID
    returned_by_technician_employee_code: str
    returned_by_technician_name: str
    received_by_user_id: UUID
    received_by_user_name: str
    returned_at: datetime
    notes: str | None
    items: list[PartReturnItemResponse]


class PartIssueReturnableItemSummary(BaseModel):
    """Issued vs consumed vs returned (by condition) vs outstanding breakdown for one issue line."""

    model_config = ConfigDict(from_attributes=True)

    issue_item_id: UUID
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    returned_good_quantity: Decimal
    returned_damaged_quantity: Decimal
    returned_defective_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal


class PartIssueReturnableSummaryResponse(BaseModel):
    """Return eligibility and per-item outstanding breakdown for a part issue batch."""

    model_config = ConfigDict(from_attributes=True)

    part_issue_id: UUID
    part_request_id: UUID
    job_id: UUID
    job_number: str
    job_status: str
    issued_to_technician_id: UUID
    issued_to_technician_employee_code: str
    issued_to_technician_name: str
    is_eligible_for_return: bool
    return_count: int = Field(..., ge=0)
    items: list[PartIssueReturnableItemSummary]
