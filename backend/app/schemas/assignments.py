"""Pydantic request/response schemas for technician job assignments (M5-04 / KAN-286)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.repositories.assignments import AssignmentRole, AssignmentStatus
from app.schemas.fields import BlankToNone, SafeText


class JobAssignmentCreate(BaseModel):
    """Assign an active technician to an approved/active service job."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    technician_id: UUID
    assignment_role: AssignmentRole = AssignmentRole.PRIMARY
    change_note: Annotated[Annotated[SafeText, Field(max_length=1000)] | None, BlankToNone] = None


class JobAssignmentUpdate(BaseModel):
    """Update role or transition status on an active assignment."""

    model_config = ConfigDict(extra="forbid")

    assignment_role: AssignmentRole | None = None
    assignment_status: AssignmentStatus | None = None


class JobAssignmentReassign(BaseModel):
    """Atomically cancel an active assignment and assign a replacement technician."""

    model_config = ConfigDict(extra="forbid")

    new_technician_id: UUID
    assignment_role: AssignmentRole | None = None


class JobAssignmentResponse(BaseModel):
    """Assignment row returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    assignment_id: UUID
    job_id: UUID
    technician_id: UUID
    assigned_by_user_id: UUID
    assignment_role: AssignmentRole
    assignment_status: AssignmentStatus
    assigned_at: datetime
    unassigned_at: datetime | None
