"""Pydantic schemas for technician assigned work & field visit outcomes (M5-06 / KAN-288)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.models.service_job import JobPriority, JobStatus, ServiceMode
from app.models.service_request import ServiceCategory
from app.repositories.assigned_work import VisitOutcomeStatus
from app.repositories.assignments import AssignmentRole, AssignmentStatus
from app.schemas.fields import BlankToNone, SafeText


class AssignedJobResponse(BaseModel):
    """Assigned job summary returned to the owning technician."""

    model_config = ConfigDict(from_attributes=True)

    assignment_id: UUID
    job_id: UUID
    job_number: str
    job_type: ServiceCategory
    service_mode: ServiceMode
    priority: JobPriority
    current_status: JobStatus
    assignment_role: AssignmentRole
    assignment_status: AssignmentStatus
    assigned_at: datetime
    target_completion_at: datetime | None
    received_at: datetime
    notes: str | None


class TechnicianVisitResponse(BaseModel):
    """Scheduled appointment scoped to the owning technician."""

    model_config = ConfigDict(from_attributes=True)

    appointment_id: UUID
    job_id: UUID
    technician_id: UUID
    scheduled_start: datetime
    scheduled_end: datetime
    actual_start: datetime | None
    actual_end: datetime | None
    visit_status: str
    customer_confirmation_status: str
    outcome_notes: str | None


class VisitOutcomeRequest(BaseModel):
    """Outcome logged by the assigned technician for a field visit."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    visit_status: VisitOutcomeStatus
    actual_start: AwareDatetime | None = None
    actual_end: AwareDatetime | None = None
    outcome_notes: Annotated[Annotated[SafeText, Field(max_length=2000)] | None, BlankToNone] = None
