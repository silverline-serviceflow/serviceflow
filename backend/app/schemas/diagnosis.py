"""Diagnosis schemas."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.fields import BlankToNone, SafeText

OptionalDetails = Annotated[Annotated[SafeText, Field(max_length=4000)] | None, BlankToNone]


class DiagnosisCreate(BaseModel):
    """What the signed-in technician found and did. The server records who and when."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    findings: Annotated[SafeText, Field(min_length=1, max_length=4000)]
    recommended_action: OptionalDetails = None
    work_performed: OptionalDetails = None
    notes: OptionalDetails = None


class DiagnosisResponse(BaseModel):
    """Diagnosis returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    diagnosis_id: UUID
    job_id: UUID
    technician_id: UUID
    findings: str
    recommended_action: str | None
    work_performed: str | None
    notes: str | None
    diagnosed_at: datetime
