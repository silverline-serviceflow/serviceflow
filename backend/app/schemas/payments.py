"""Pydantic request/response schemas for service job payments (M5-07 / KAN-323)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.repositories.payments import PaymentMethod, PaymentStatus
from app.schemas.fields import BlankToNone, SafeText

PaymentAmount = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class PaymentCreate(BaseModel):
    """Record a full or partial payment against a service job."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_id: UUID
    amount: PaymentAmount
    payment_method: PaymentMethod
    payment_status: PaymentStatus = PaymentStatus.COMPLETED
    transaction_reference: Annotated[
        Annotated[SafeText, Field(max_length=100)] | None, BlankToNone
    ] = None
    paid_at: AwareDatetime | None = None


class PaymentStatusUpdate(BaseModel):
    """Update lifecycle status on an existing payment record."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    payment_status: PaymentStatus
    transaction_reference: Annotated[
        Annotated[SafeText, Field(max_length=100)] | None, BlankToNone
    ] = None
    paid_at: AwareDatetime | None = None


class PaymentResponse(BaseModel):
    """Payment record returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    payment_id: UUID
    job_id: UUID
    received_by_user_id: UUID
    amount: Decimal
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    transaction_reference: str | None
    paid_at: datetime | None
    created_at: datetime


class JobPaymentSummaryResponse(BaseModel):
    """Aggregated payment summary for a service job (for M4-07 closure checks)."""

    model_config = ConfigDict(from_attributes=True)

    job_id: UUID
    final_cost: Decimal | None
    total_completed_paid: Decimal
    remaining_balance: Decimal | None
    is_fully_paid: bool
    payment_count: int
