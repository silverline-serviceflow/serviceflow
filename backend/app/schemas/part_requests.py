"""Pydantic v2 schemas for M6-03 technician parts request creation and retrieval."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_REQUEST_ITEMS = 100
MAX_REQUEST_QUANTITY = Decimal("999999999.999")
MAX_ITEM_NOTE_LENGTH = 500
MAX_REVIEW_NOTE_LENGTH = 1000


class PartRequestItemDecision(StrEnum):
    """Manager review action for an individual requested part line."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"


class PartRequestStatus(StrEnum):
    """Approved part request header statuses aligned with ck_part_request_request_status."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    PARTIALLY_APPROVED = "PARTIALLY_APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class PartRequestItemStatus(StrEnum):
    """Approved part request item statuses aligned with ck_part_request_item_item_status."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    PARTIALLY_APPROVED = "PARTIALLY_APPROVED"
    REJECTED = "REJECTED"


def _reject_control_characters(value: str, field_label: str) -> None:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field_label} must not contain control characters.")


class CreatePartRequestItemInput(BaseModel):
    """Single requested part line item within a parts request submission."""

    model_config = ConfigDict(extra="forbid")

    part_id: UUID
    requested_quantity: Decimal = Field(
        ...,
        gt=Decimal("0"),
        le=MAX_REQUEST_QUANTITY,
        max_digits=12,
        decimal_places=3,
    )
    notes: str | None = Field(default=None, max_length=MAX_ITEM_NOTE_LENGTH)

    @field_validator("requested_quantity")
    @classmethod
    def validate_requested_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= Decimal("0"):
            raise ValueError("Requested quantity must be greater than zero.")
        return value

    @field_validator("notes")
    @classmethod
    def validate_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        _reject_control_characters(value, "Item notes")
        cleaned = value.strip()
        return cleaned or None


class CreatePartRequestRequest(BaseModel):
    """Payload for a technician submitting a parts request against an assigned service job."""

    model_config = ConfigDict(extra="forbid")

    job_id: UUID
    items: list[CreatePartRequestItemInput] = Field(
        ...,
        min_length=1,
        max_length=MAX_REQUEST_ITEMS,
    )

    @model_validator(mode="after")
    def validate_unique_parts(self) -> "CreatePartRequestRequest":
        seen_part_ids: set[UUID] = set()
        for item in self.items:
            if item.part_id in seen_part_ids:
                raise ValueError(
                    "Duplicate part_id entries are not allowed within the same parts request."
                )
            seen_part_ids.add(item.part_id)
        return self


class PartRequestItemResponse(BaseModel):
    """Public representation of a persisted part_request_item line."""

    model_config = ConfigDict(from_attributes=True)

    request_item_id: UUID
    part_request_id: UUID
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    requested_quantity: Decimal
    approved_quantity: Decimal
    item_status: PartRequestItemStatus
    notes: str | None


class PartRequestResponse(BaseModel):
    """Public representation of a technician's parts request header with job info and items."""

    model_config = ConfigDict(from_attributes=True)

    part_request_id: UUID
    job_id: UUID
    job_number: str
    job_type: str
    job_status: str
    requested_by_technician_id: UUID
    requested_by_technician_employee_code: str
    requested_by_technician_name: str
    request_status: PartRequestStatus
    requested_at: datetime
    reviewed_by_user_id: UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    items: list[PartRequestItemResponse]


class PartRequestItemStatusSummary(BaseModel):
    """Lightweight line-item status projection for status retrieval."""

    model_config = ConfigDict(from_attributes=True)

    request_item_id: UUID
    part_id: UUID
    sku: str
    requested_quantity: Decimal
    approved_quantity: Decimal
    item_status: PartRequestItemStatus


class PartRequestStatusResponse(BaseModel):
    """Focused status view for a technician's parts request."""

    model_config = ConfigDict(from_attributes=True)

    part_request_id: UUID
    job_id: UUID
    job_number: str
    job_status: str
    requested_by_technician_id: UUID
    request_status: PartRequestStatus
    requested_at: datetime
    reviewed_by_user_id: UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    item_count: int = Field(..., ge=0)
    item_statuses: list[PartRequestItemStatusSummary]


class ReviewPartRequestItemInput(BaseModel):
    """Single item-level approve or reject decision submitted by a Manager (M6-04)."""

    model_config = ConfigDict(extra="forbid")

    request_item_id: UUID
    decision: PartRequestItemDecision
    approved_quantity: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        le=MAX_REQUEST_QUANTITY,
        max_digits=12,
        decimal_places=3,
    )

    @field_validator("approved_quantity", mode="before")
    @classmethod
    def reject_boolean_quantity(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Approved quantity must be a valid decimal number.")
        return value

    @field_validator("approved_quantity")
    @classmethod
    def validate_approved_quantity_finite(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        if not value.is_finite() or value < Decimal("0"):
            raise ValueError("Approved quantity must be a finite non-negative decimal.")
        return value

    @model_validator(mode="after")
    def validate_decision_quantity_rules(self) -> "ReviewPartRequestItemInput":
        if self.decision is PartRequestItemDecision.APPROVE:
            if self.approved_quantity is None or self.approved_quantity <= Decimal("0"):
                raise ValueError(
                    "Approved quantity must be greater than zero when decision is APPROVE."
                )
        else:
            if self.approved_quantity is not None and self.approved_quantity != Decimal("0"):
                raise ValueError(
                    "Approved quantity must be zero (or omitted) when decision is REJECT."
                )
            self.approved_quantity = Decimal("0.000")
        return self


class ReviewPartRequestRequest(BaseModel):
    """Manager payload to approve, partially approve, or reject a pending parts request (M6-04)."""

    model_config = ConfigDict(extra="forbid")

    items: list[ReviewPartRequestItemInput] = Field(
        ...,
        min_length=1,
        max_length=MAX_REQUEST_ITEMS,
    )
    review_note: str | None = Field(default=None, max_length=MAX_REVIEW_NOTE_LENGTH)

    @field_validator("review_note")
    @classmethod
    def validate_review_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        _reject_control_characters(value, "Review note")
        cleaned = value.strip()
        return cleaned or None

    @model_validator(mode="after")
    def validate_unique_request_items(self) -> "ReviewPartRequestRequest":
        seen_ids: set[UUID] = set()
        for item in self.items:
            if item.request_item_id in seen_ids:
                raise ValueError(
                    "Duplicate request_item_id entries are not allowed within the same review."
                )
            seen_ids.add(item.request_item_id)
        return self
