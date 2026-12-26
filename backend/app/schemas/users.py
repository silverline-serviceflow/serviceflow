"""Pydantic v2 schemas for Manager-only internal staff user & role administration (M3-05)."""

import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.rbac import ROLE_DISPLAY_NAMES, StaffRole
from app.repositories.staff_users import RoleRecord

_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,59}$")


def _validate_strong_password(password: str) -> str:
    if any(ch.isspace() for ch in password):
        raise ValueError("Password must not contain whitespace.")
    if not any(ch.isupper() for ch in password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not any(ch.islower() for ch in password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not any(ch.isdigit() for ch in password):
        raise ValueError("Password must include at least one digit.")
    return password


class RoleSummary(BaseModel):
    """Public metadata for one of the three standard staff roles."""

    role_id: UUID
    role_name: StaffRole
    display_name: str
    description: str | None = None

    @classmethod
    def from_record(cls, record: RoleRecord) -> "RoleSummary":
        return cls(
            role_id=record.role_id,
            role_name=record.role_name,
            display_name=ROLE_DISPLAY_NAMES[record.role_name],
            description=record.description,
        )


class CreateStaffUserRequest(BaseModel):
    """Payload for MANAGER creation of an internal staff account (KAN-192)."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=2, max_length=150)
    email: EmailStr = Field(..., max_length=254)
    username: str = Field(..., min_length=3, max_length=60)
    password: str = Field(..., min_length=10, max_length=128, repr=False)
    phone: str | None = Field(default=None, max_length=20)
    roles: list[StaffRole] = Field(..., min_length=1)
    is_active: bool = Field(default=True)

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("full_name must be at least 2 characters.")
        return stripped

    @field_validator("email", mode="after")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _USERNAME_RE.fullmatch(normalized):
            raise ValueError(
                "username must be 3-60 characters starting with a letter or digit and "
                "containing only lowercase letters, digits, '.', '_', or '-'."
            )
        return normalized

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        return _validate_strong_password(value)

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("roles")
    @classmethod
    def deduplicate_roles(cls, value: list[StaffRole]) -> list[StaffRole]:
        return list(dict.fromkeys(value))


class UpdateStaffStatusRequest(BaseModel):
    """Payload for activating or deactivating an internal staff account (KAN-194)."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool


class UpdateStaffRolesRequest(BaseModel):
    """Payload for replacing a staff user's assigned roles (KAN-195)."""

    model_config = ConfigDict(extra="forbid")

    roles: list[StaffRole] = Field(..., min_length=1)

    @field_validator("roles")
    @classmethod
    def deduplicate_roles(cls, value: list[StaffRole]) -> list[StaffRole]:
        return list(dict.fromkeys(value))
