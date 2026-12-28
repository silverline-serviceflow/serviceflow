"""Pydantic v2 schemas for M6-05 Manager parts issuing from the common SHOP location."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.part_requests import PartRequestItemStatus, PartRequestStatus

MAX_ISSUE_ITEMS = 100
MAX_ISSUE_QUANTITY = Decimal("999999999.999")
MAX_ISSUE_NOTE_LENGTH = 500
MAX_REFERENCE_CODE_LENGTH = 100


def _reject_control_characters(value: str, field_label: str) -> None:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field_label} must not contain control characters.")


class CreatePartIssueItemInput(BaseModel):
    """Single approved request line item to issue from common SHOP stock."""

    model_config = ConfigDict(extra="forbid")

    request_item_id: UUID
    issued_quantity: Decimal = Field(
        ...,
        gt=Decimal("0"),
        le=MAX_ISSUE_QUANTITY,
        max_digits=12,
        decimal_places=3,
    )

    @field_validator("issued_quantity", mode="before")
    @classmethod
    def reject_boolean_quantity(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Issued quantity must be a valid decimal number.")
        return value

    @field_validator("issued_quantity")
    @classmethod
    def validate_issued_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= Decimal("0"):
            raise ValueError("Issued quantity must be greater than zero.")
        return value


class CreatePartIssueRequest(BaseModel):
    """Manager payload to issue approved parts from the single common SHOP location (M6-05)."""

    model_config = ConfigDict(extra="forbid")

    part_request_id: UUID
    items: list[CreatePartIssueItemInput] = Field(
        ...,
        min_length=1,
        max_length=MAX_ISSUE_ITEMS,
    )
    notes: str | None = Field(default=None, max_length=MAX_ISSUE_NOTE_LENGTH)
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
        _reject_control_characters(value, "Issue notes")
        cleaned = value.strip()
        if cleaned.upper().startswith("[REF:"):
            raise ValueError("Issue notes must not start with the reserved '[REF:' prefix.")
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
    def validate_unique_request_items(self) -> "CreatePartIssueRequest":
        seen_ids: set[UUID] = set()
        for item in self.items:
            if item.request_item_id in seen_ids:
                raise ValueError(
                    "Duplicate request_item_id entries are not allowed within the same issue."
                )
            seen_ids.add(item.request_item_id)
        return self


class PartIssueItemResponse(BaseModel):
    """Persisted part_issue_item line with linked movement and issuance balance details."""

    model_config = ConfigDict(from_attributes=True)

    issue_item_id: UUID
    part_issue_id: UUID
    request_item_id: UUID
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    requested_quantity: Decimal
    approved_quantity: Decimal
    issued_quantity: Decimal
    total_issued_quantity: Decimal
    remaining_approved_quantity: Decimal
    movement_id: UUID | None
    shop_balance_after: Decimal | None


class PartIssueResponse(BaseModel):
    """Persisted part_issue header with job, technician, source SHOP location, and items."""

    model_config = ConfigDict(from_attributes=True)

    part_issue_id: UUID
    part_request_id: UUID
    job_id: UUID
    job_number: str
    issued_to_technician_id: UUID
    issued_to_technician_employee_code: str
    issued_to_technician_name: str
    source_location_id: UUID
    source_location_name: str
    destination_location_id: UUID | None
    issued_by_user_id: UUID
    issued_at: datetime
    notes: str | None
    items: list[PartIssueItemResponse]


class PartRequestIssuanceItemSummary(BaseModel):
    """Approved vs issued vs remaining approved summary for a single request item."""

    model_config = ConfigDict(from_attributes=True)

    request_item_id: UUID
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    item_status: PartRequestItemStatus
    requested_quantity: Decimal
    approved_quantity: Decimal
    total_issued_quantity: Decimal
    remaining_approved_quantity: Decimal


class PartRequestIssuanceSummaryResponse(BaseModel):
    """Issuance readiness and remaining approved quantities for a part request."""

    model_config = ConfigDict(from_attributes=True)

    part_request_id: UUID
    job_id: UUID
    job_number: str
    requested_by_technician_id: UUID
    requested_by_technician_employee_code: str
    requested_by_technician_name: str
    request_status: PartRequestStatus
    is_eligible_for_issue: bool
    issue_count: int = Field(..., ge=0)
    items: list[PartRequestIssuanceItemSummary]
