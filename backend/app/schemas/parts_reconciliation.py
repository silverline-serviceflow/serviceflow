"""Pydantic v2 schemas for M6-08 outstanding custody and parts reconciliation."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.part_returns import PartReturnItemCondition
from app.schemas.stock import StockMovementType

MAX_RECONCILIATION_QUANTITY = Decimal("999999999.999")
MIN_RECONCILIATION_REASON_LENGTH = 5
MAX_RECONCILIATION_REASON_LENGTH = 500
MAX_REFERENCE_CODE_LENGTH = 100


class ReconciliationDiscrepancyType(StrEnum):
    """Approved discrepancy classifications for Manager-authorized custody write-offs."""

    LOST = "LOST"
    DAMAGED_WRITE_OFF = "DAMAGED_WRITE_OFF"
    OTHER_ADJUSTMENT = "OTHER_ADJUSTMENT"


def _reject_control_characters(value: str, field_label: str) -> None:
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field_label} must not contain control characters.")


class CreateReconciliationAdjustmentRequest(BaseModel):
    """Manager-only payload to resolve an unresolved custody discrepancy audibly (M6-08)."""

    model_config = ConfigDict(extra="forbid")

    issue_item_id: UUID
    adjustment_quantity: Decimal = Field(
        ...,
        gt=Decimal("0"),
        le=MAX_RECONCILIATION_QUANTITY,
        max_digits=12,
        decimal_places=3,
    )
    discrepancy_type: ReconciliationDiscrepancyType
    reason: str = Field(
        ...,
        min_length=MIN_RECONCILIATION_REASON_LENGTH,
        max_length=MAX_RECONCILIATION_REASON_LENGTH,
    )
    reference_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=MAX_REFERENCE_CODE_LENGTH,
    )

    @field_validator("adjustment_quantity", mode="before")
    @classmethod
    def reject_boolean_quantity(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Adjustment quantity must be a valid decimal number.")
        return value

    @field_validator("adjustment_quantity")
    @classmethod
    def validate_adjustment_quantity(cls, value: Decimal) -> Decimal:
        if not value.is_finite() or value <= Decimal("0"):
            raise ValueError("Adjustment quantity must be greater than zero.")
        return value

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        _reject_control_characters(value, "Discrepancy reason")
        cleaned = value.strip()
        if len(cleaned) < MIN_RECONCILIATION_REASON_LENGTH:
            raise ValueError(
                f"Discrepancy reason must contain at least {MIN_RECONCILIATION_REASON_LENGTH} "
                "characters."
            )
        upper = cleaned.upper()
        if upper.startswith("[REF:") or upper.startswith("[RECON:"):
            raise ValueError(
                "Discrepancy reason must not start with reserved '[REF:' or '[RECON:' prefixes."
            )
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


class IssueItemReconciliationResponse(BaseModel):
    """Reconciliation status and derived quantities for one issued part line item."""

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
    technician_id: UUID
    technician_employee_code: str
    technician_name: str
    issued_at: datetime
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    returned_good_quantity: Decimal
    returned_damaged_quantity: Decimal
    returned_defective_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    outstanding_quantity: Decimal
    is_reconciled: bool


class ConsumptionTraceEntry(BaseModel):
    """Source consumption transaction linked to an issued line item."""

    model_config = ConfigDict(from_attributes=True)

    consumption_id: UUID
    consumed_quantity: Decimal
    recorded_by_user_id: UUID
    consumed_at: datetime
    movement_id: UUID | None
    notes: str | None


class ReturnTraceEntry(BaseModel):
    """Source return transaction linked to an issued line item."""

    model_config = ConfigDict(from_attributes=True)

    part_return_id: UUID
    return_item_id: UUID
    returned_quantity: Decimal
    item_condition: PartReturnItemCondition
    restocked_to_shop: bool
    received_by_user_id: UUID
    returned_at: datetime
    movement_id: UUID | None
    movement_type: StockMovementType | None
    notes: str | None


class DiscrepancyAdjustmentTraceEntry(BaseModel):
    """Source Manager-authorized discrepancy adjustment movement linked to an issue line."""

    model_config = ConfigDict(from_attributes=True)

    movement_id: UUID
    movement_type: StockMovementType
    discrepancy_type: ReconciliationDiscrepancyType
    adjusted_quantity: Decimal
    performed_by_user_id: UUID
    performed_by_user_name: str
    created_at: datetime
    reference_note: str | None


class IssueItemReconciliationDetailResponse(IssueItemReconciliationResponse):
    """Full traceable reconciliation breakdown with all source transactions."""

    consumptions: list[ConsumptionTraceEntry]
    returns: list[ReturnTraceEntry]
    adjustments: list[DiscrepancyAdjustmentTraceEntry]


class ReconciliationAdjustmentResponse(BaseModel):
    """Result of a Manager-authorized custody discrepancy adjustment (M6-08)."""

    model_config = ConfigDict(from_attributes=True)

    movement_id: UUID
    movement_type: StockMovementType
    discrepancy_type: ReconciliationDiscrepancyType
    issue_item_id: UUID
    part_issue_id: UUID
    job_id: UUID
    job_number: str
    part_id: UUID
    sku: str
    part_name: str
    technician_id: UUID
    technician_employee_code: str
    technician_name: str
    adjusted_quantity: Decimal
    performed_by_user_id: UUID
    performed_by_user_name: str
    created_at: datetime
    reference_note: str | None
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    outstanding_quantity: Decimal
    is_reconciled: bool


class TechnicianCustodySummaryResponse(BaseModel):
    """Aggregated outstanding custody report for one technician."""

    model_config = ConfigDict(from_attributes=True)

    technician_id: UUID
    technician_employee_code: str
    technician_name: str
    employment_status: str
    total_issue_items: int = Field(..., ge=0)
    unresolved_issue_items: int = Field(..., ge=0)
    unresolved_issue_count: int = Field(..., ge=0)
    total_issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    total_outstanding_quantity: Decimal
    items: list[IssueItemReconciliationResponse]


class UnresolvedPartIssueSummaryResponse(BaseModel):
    """Part issue batch with one or more unresolved outstanding line items."""

    model_config = ConfigDict(from_attributes=True)

    part_issue_id: UUID
    part_request_id: UUID
    job_id: UUID
    job_number: str
    job_status: str
    technician_id: UUID
    technician_employee_code: str
    technician_name: str
    issued_at: datetime
    total_items: int = Field(..., ge=0)
    unresolved_item_count: int = Field(..., ge=0)
    total_issued_quantity: Decimal
    total_outstanding_quantity: Decimal
    items: list[IssueItemReconciliationResponse]


class JobClosureReconciliationResponse(BaseModel):
    """Job closure reconciliation gate status coordinated with M4 job completion."""

    model_config = ConfigDict(from_attributes=True)

    job_id: UUID
    job_number: str
    job_status: str
    can_close_job: bool
    is_reconciled: bool
    total_issue_items: int = Field(..., ge=0)
    unresolved_issue_count: int = Field(..., ge=0)
    unresolved_item_count: int = Field(..., ge=0)
    total_issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    total_adjusted_quantity: Decimal
    total_outstanding_quantity: Decimal
    blocking_reason: str | None
    unresolved_items: list[IssueItemReconciliationResponse]
