"""Pydantic v2 schemas for M6-09 stock movement history ledger and inventory reports."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.parts_reconciliation import TechnicianCustodySummaryResponse
from app.schemas.stock import StockLocationType, StockMovementType


class LowStockSeverity(StrEnum):
    """Reorder threshold status for active catalogue parts at the common SHOP location."""

    OUT_OF_STOCK = "OUT_OF_STOCK"
    BELOW_REORDER_LEVEL = "BELOW_REORDER_LEVEL"
    AT_REORDER_LEVEL = "AT_REORDER_LEVEL"


class StockMovementDetailResponse(BaseModel):
    """Read-only chronological stock movement ledger entry with full traceability metadata."""

    model_config = ConfigDict(from_attributes=True)

    movement_id: UUID
    movement_type: StockMovementType
    quantity: Decimal
    created_at: datetime
    reference_note: str | None
    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    from_location_id: UUID | None
    from_location_name: str | None
    to_location_id: UUID | None
    to_location_name: str | None
    related_job_id: UUID | None
    job_number: str | None
    issue_item_id: UUID | None
    part_issue_id: UUID | None
    consumption_id: UUID | None
    return_item_id: UUID | None
    part_return_id: UUID | None
    technician_id: UUID | None
    technician_employee_code: str | None
    technician_name: str | None
    performed_by_user_id: UUID
    performed_by_user_name: str


class StockByLocationReportItemResponse(BaseModel):
    """Stock-by-location report row reconciled live against the stock movement ledger."""

    model_config = ConfigDict(from_attributes=True)

    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    part_is_active: bool
    reorder_level: Decimal
    stock_location_id: UUID
    location_name: str
    location_type: StockLocationType
    quantity_on_hand: Decimal
    ledger_net_quantity: Decimal
    reconciliation_delta: Decimal
    is_balanced: bool
    outstanding_custody_quantity: Decimal
    is_low_stock: bool
    updated_at: datetime | None


class TechnicianCustodyReportResponse(BaseModel):
    """Organization-wide technician outstanding custody report envelope (M6-09)."""

    model_config = ConfigDict(from_attributes=True)

    generated_at: datetime
    unresolved_only: bool
    total_technicians: int = Field(..., ge=0)
    total_unresolved_items: int = Field(..., ge=0)
    total_outstanding_quantity: Decimal
    technicians: list[TechnicianCustodySummaryResponse]


class LowStockReportItemResponse(BaseModel):
    """Active catalogue part at or below its reorder level at the common SHOP location."""

    model_config = ConfigDict(from_attributes=True)

    part_id: UUID
    sku: str
    part_name: str
    unit_of_measure: str
    stock_location_id: UUID | None
    location_name: str | None
    quantity_on_hand: Decimal
    reorder_level: Decimal
    shortfall_quantity: Decimal
    severity: LowStockSeverity
    has_balance_record: bool
    updated_at: datetime | None
