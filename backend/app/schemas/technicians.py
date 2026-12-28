"""Pydantic v2 schemas for technician profile management (M5-01 / KAN-283)."""

import re
from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.repositories.technicians import EmploymentStatus, TechnicianRecord

_EMPLOYEE_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,19}$")


def _normalize_and_validate_employee_code(value: str) -> str:
    normalized = value.strip().upper()
    if not _EMPLOYEE_CODE_RE.fullmatch(normalized):
        raise ValueError(
            "employee_code must be 2-20 characters starting with a letter or digit and "
            "containing only uppercase letters, digits, '_' or '-'."
        )
    return normalized


class CreateTechnicianRequest(BaseModel):
    """Payload for Manager creation of a technician profile linked to an `app_user`."""

    model_config = ConfigDict(extra="forbid")

    user_id: UUID
    employee_code: str | None = Field(
        default=None,
        min_length=2,
        max_length=20,
        description="Optional unique employee code. Auto-generated (TECH-XXXX) when omitted.",
    )
    employment_status: EmploymentStatus = Field(default=EmploymentStatus.ACTIVE)
    joined_at: date | None = Field(default=None)

    @field_validator("employee_code")
    @classmethod
    def validate_employee_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_and_validate_employee_code(value)


class UpdateTechnicianRequest(BaseModel):
    """Payload for updating mutable fields on an existing technician profile."""

    model_config = ConfigDict(extra="forbid")

    employee_code: str | None = Field(default=None, min_length=2, max_length=20)
    employment_status: EmploymentStatus | None = Field(default=None)
    joined_at: date | None = Field(default=None)

    @field_validator("employee_code")
    @classmethod
    def validate_employee_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_and_validate_employee_code(value)


class TechnicianResponse(BaseModel):
    """API representation of a technician profile with linked safe staff user details."""

    technician_id: UUID
    user_id: UUID
    employee_code: str
    employment_status: EmploymentStatus
    joined_at: date | None = None
    full_name: str | None = None
    username: str | None = None
    email: str | None = None
    phone: str | None = None
    user_is_active: bool | None = None

    @classmethod
    def from_record(cls, record: TechnicianRecord) -> "TechnicianResponse":
        return cls(
            technician_id=record.technician_id,
            user_id=record.user_id,
            employee_code=record.employee_code,
            employment_status=record.employment_status,
            joined_at=record.joined_at,
            full_name=record.full_name,
            username=record.username,
            email=record.email,
            phone=record.phone,
            user_is_active=record.user_is_active,
        )
