"""Pydantic request/response schemas for warranty management (M5-08 / KAN-324)."""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.repositories.warranties import WarrantyStatus, WarrantyType
from app.schemas.fields import BlankToNone, SafeText


class WarrantyCreate(BaseModel):
    """Register a warranty linked to a device, a service job, or both."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    device_id: UUID | None = None
    service_job_id: UUID | None = None
    warranty_type: WarrantyType
    warranty_start: date
    warranty_end: date
    terms: Annotated[Annotated[SafeText, Field(max_length=2000)] | None, BlankToNone] = None
    warranty_status: WarrantyStatus = WarrantyStatus.ACTIVE


class WarrantyUpdate(BaseModel):
    """Update dates, terms, or status on an ACTIVE warranty."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    warranty_start: date | None = None
    warranty_end: date | None = None
    terms: Annotated[Annotated[SafeText, Field(max_length=2000)] | None, BlankToNone] = None
    warranty_status: WarrantyStatus | None = None


class WarrantyResponse(BaseModel):
    """Warranty record returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    warranty_id: UUID
    device_id: UUID | None
    service_job_id: UUID | None
    warranty_type: WarrantyType
    warranty_start: date
    warranty_end: date
    terms: str | None
    warranty_status: WarrantyStatus
    created_at: datetime


class WarrantyCheckResponse(BaseModel):
    """Result of checking whether a warranty is active on a given date."""

    warranty_id: UUID
    checked_on: date
    is_active: bool
    warranty_status: WarrantyStatus
    warranty_start: date
    warranty_end: date
