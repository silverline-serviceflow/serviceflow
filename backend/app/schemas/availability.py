"""Pydantic v2 schemas for technician availability management (M5-03 / KAN-285)."""

from datetime import date, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.repositories.availability import AvailabilityRecord


class CreateAvailabilityRequest(BaseModel):
    """Payload for creating a regular technician availability window."""

    model_config = ConfigDict(extra="forbid")

    day_of_week: int = Field(
        ...,
        ge=0,
        le=6,
        description="Day of week using Python weekday numbering: 0=Monday .. 6=Sunday.",
    )
    start_time: time
    end_time: time
    effective_from: date
    effective_to: date | None = Field(default=None)

    @model_validator(mode="after")
    def validate_ranges(self) -> "CreateAvailabilityRequest":
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be earlier than end_time.")
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must be on or after effective_from.")
        return self


class UpdateAvailabilityRequest(BaseModel):
    """Payload for partially updating a technician availability window."""

    model_config = ConfigDict(extra="forbid")

    day_of_week: int | None = Field(default=None, ge=0, le=6)
    start_time: time | None = Field(default=None)
    end_time: time | None = Field(default=None)
    effective_from: date | None = Field(default=None)
    effective_to: date | None = Field(default=None)


class AvailabilityResponse(BaseModel):
    """API representation of a technician availability window."""

    availability_id: UUID
    technician_id: UUID
    day_of_week: int
    start_time: time
    end_time: time
    effective_from: date
    effective_to: date | None = None

    @classmethod
    def from_record(cls, record: AvailabilityRecord) -> "AvailabilityResponse":
        return cls(
            availability_id=record.availability_id,
            technician_id=record.technician_id,
            day_of_week=record.day_of_week,
            start_time=record.start_time,
            end_time=record.end_time,
            effective_from=record.effective_from,
            effective_to=record.effective_to,
        )


class AvailabilityCheckResponse(BaseModel):
    """Result of checking whether a technician is available for a specific date/time window."""

    technician_id: UUID
    target_date: date
    day_of_week: int
    start_time: time
    end_time: time
    is_available: bool
    matching_windows: list[AvailabilityResponse]
