"""Final cost and handover schemas."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.job_handover import HandoverOutcome
from app.schemas.fields import BlankToNone, SafeText
from app.schemas.service_job import Cost


class FinalCostUpdate(BaseModel):
    """The final charge. Use 0 for free or warranty work."""

    model_config = ConfigDict(extra="forbid")

    final_cost: Cost


class HandoverCreate(BaseModel):
    """Who received the device or service. The server records the staff member and time."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    received_by_name: Annotated[SafeText, Field(min_length=1, max_length=150)]
    outcome: HandoverOutcome
    note: Annotated[Annotated[SafeText, Field(max_length=1000)] | None, BlankToNone] = None


class HandoverResponse(BaseModel):
    """Handover returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    handover_id: UUID
    job_id: UUID
    recorded_by_user_id: UUID
    received_by_name: str
    outcome: HandoverOutcome
    note: str | None
    handed_over_at: datetime
