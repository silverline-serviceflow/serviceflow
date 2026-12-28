"""Service job schemas."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.models.service_job import JobPriority, JobStatus, ServiceMode
from app.models.service_request import ServiceCategory
from app.schemas.fields import BlankToNone, SafeText

_LATEST_TARGET = datetime(2100, 1, 1, tzinfo=UTC)


def _validate_target(value: datetime) -> datetime:
    if not datetime.now(UTC) <= value < _LATEST_TARGET:
        raise PydanticCustomError(
            "invalid_target_completion", "Target completion must be a realistic future time."
        )
    return value


def _validate_cost(value: Decimal) -> Decimal:
    if value < 0:
        raise PydanticCustomError("negative_cost", "Cost cannot be negative.")
    return value


Cost = Annotated[Decimal, Field(max_digits=12, decimal_places=2), AfterValidator(_validate_cost)]


class ServiceJobCreate(BaseModel):
    """Details a manager records when turning a request into a job."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    job_type: ServiceCategory
    service_mode: ServiceMode
    priority: JobPriority = JobPriority.NORMAL
    estimated_cost: Cost | None = None
    target_completion_at: Annotated[AwareDatetime, AfterValidator(_validate_target)] | None = None
    notes: Annotated[Annotated[SafeText, Field(max_length=2000)] | None, BlankToNone] = None


class JobStatusUpdate(BaseModel):
    """A job status change with an optional reason."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    new_status: JobStatus
    change_note: Annotated[Annotated[SafeText, Field(max_length=1000)] | None, BlankToNone] = None


class ServiceJobResponse(BaseModel):
    """Job card returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    job_id: UUID
    job_number: str
    request_id: UUID
    created_by_user_id: UUID
    job_type: ServiceCategory
    service_mode: ServiceMode
    priority: JobPriority
    current_status: JobStatus
    estimated_cost: Decimal | None
    final_cost: Decimal | None
    received_at: datetime
    target_completion_at: datetime | None
    completed_at: datetime | None
    notes: str | None


class JobStatusHistoryResponse(BaseModel):
    """One recorded job status change. The first entry has no previous status."""

    model_config = ConfigDict(from_attributes=True)

    history_id: UUID
    job_id: UUID
    changed_by_user_id: UUID
    previous_status: JobStatus | None
    new_status: JobStatus
    change_note: str | None
    changed_at: datetime
