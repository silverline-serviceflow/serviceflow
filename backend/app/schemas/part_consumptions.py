"""Pydantic v2 schemas for M6-06 technician parts consumption recording and retrieval."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_CONSUMPTION_QUANTITY = Decimal("999999999.999")
MAX_CONSUMPTION_NOTE_LENGTH = 500
MAX_REFERENCE_CODE_LENGTH = 100


def _reject_control_characters(value: str, field_label: str) -> None:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field_label} must not contain control characters.")


class CreatePartConsumptionRequest(BaseModel):
    """Technician payload to record consumption against an issued part line (M6-06)."""

    model_config = ConfigDict(extra="forbid")

    issue_item_id: UUID
    consumed_quantity: Decimal = Field(
        ...,
        gt=Decimal("0"),
        le=MAX_CONSUMPTION_QUANTITY,
        max_digits=12,
        decimal_places=3,
    )
    job_id: UUID | None = Field(
        default=None,
        description="Optional service job ID cross-checked against the issued line's job.",
    )
    notes: str | None = Field(default=None, max_length=MAX_CONSUMPTION_NOTE_LENGTH)
    reference_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_REFERENCE_CODE_LENGTH,
    )

    @field_validator("consumed_quantity", mode="before")
    @classmethod
    def reject_boolean_quantity(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Consumed quantity must be a valid decimal number.")
        return value

    @field_validator("consumed_quantity")
    @classmethod
    def validate_consumed_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= Decimal("0"):
            raise ValueError("Consumed quantity must be greater than zero.")
        return value

    @field_validator("notes")
    @classmethod
    def validate_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        _reject_control_characters(value, "Consumption notes")
        cleaned = value.strip()
        if cleaned.upper().startswith("[REF:"):
            raise ValueError("Consumption notes must not start with the reserved '[REF:' prefix.")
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


class PartConsumptionResponse(BaseModel):
    """Public representation of a persisted part_consumption record with accountability totals."""

    model_config = ConfigDict(from_attributes=True)

    consumption_id: UUID
    issue_item_id: UUID
    part_issue_id: UUID
    part_request_id: UUID
    job_id: UUID
    job_number: str
    job_status: str
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    consumed_by_technician_id: UUID
    consumed_by_technician_employee_code: str
    consumed_by_technician_name: str
    recorded_by_user_id: UUID
    consumed_quantity: Decimal
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal
    movement_id: UUID | None
    consumed_at: datetime
    notes: str | None


class IssueItemOutstandingResponse(BaseModel):
    """Outstanding issued quantity breakdown for a single part_issue_item line."""

    model_config = ConfigDict(from_attributes=True)

    issue_item_id: UUID
    part_issue_id: UUID
    part_request_id: UUID
    job_id: UUID
    job_number: str
    job_status: str
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    issued_to_technician_id: UUID
    issued_to_technician_employee_code: str
    issued_to_technician_name: str
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal
    consumption_count: int = Field(..., ge=0)
