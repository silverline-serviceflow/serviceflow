"""Pydantic request/response schemas for field-service appointments (M5-05 / KAN-287)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.repositories.appointments import CustomerConfirmationStatus, VisitStatus
from app.schemas.fields import BlankToNone, SafeText


class AppointmentCreate(BaseModel):
    """Schedule a field-service visit for a job and active technician."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_id: UUID
    technician_id: UUID
    scheduled_start: AwareDatetime
    scheduled_end: AwareDatetime
    customer_confirmation_status: CustomerConfirmationStatus = CustomerConfirmationStatus.PENDING
    outcome_notes: Annotated[Annotated[SafeText, Field(max_length=2000)] | None, BlankToNone] = None
    enforce_availability: bool = False


class AppointmentUpdate(BaseModel):
    """Reschedule or update status/confirmation on an active appointment."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    technician_id: UUID | None = None
    scheduled_start: AwareDatetime | None = None
    scheduled_end: AwareDatetime | None = None
    actual_start: AwareDatetime | None = None
    actual_end: AwareDatetime | None = None
    visit_status: VisitStatus | None = None
    customer_confirmation_status: CustomerConfirmationStatus | None = None
    outcome_notes: Annotated[Annotated[SafeText, Field(max_length=2000)] | None, BlankToNone] = None
    enforce_availability: bool = False


class AppointmentResponse(BaseModel):
    """Scheduled visit returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    appointment_id: UUID
    job_id: UUID
    technician_id: UUID
    scheduled_by_user_id: UUID
    scheduled_start: datetime
    scheduled_end: datetime
    actual_start: datetime | None
    actual_end: datetime | None
    visit_status: VisitStatus
    customer_confirmation_status: CustomerConfirmationStatus
    outcome_notes: str | None
