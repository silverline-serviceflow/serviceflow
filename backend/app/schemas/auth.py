"""Pydantic v2 request and response schemas for internal staff authentication."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.rbac import StaffRole
from app.repositories.staff_users import StaffUserRecord


class StaffLoginRequest(BaseModel):
    """Credentials submitted by an internal staff member to authenticate."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(
        ...,
        min_length=1,
        max_length=254,
        description="Internal staff username or email address.",
    )
    password: str = Field(
        ...,
        min_length=1,
        max_length=128,
        repr=False,
        description="Internal staff account password.",
    )

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Username or email must not be blank.")
        return stripped


class StaffUserSummary(BaseModel):
    """Public representation of an authenticated staff user (never exposes password_hash)."""

    user_id: UUID
    full_name: str
    email: str
    username: str
    phone: str | None = None
    is_active: bool
    roles: list[StaffRole]
    created_at: datetime
    last_login_at: datetime | None = None

    @classmethod
    def from_record(cls, record: StaffUserRecord) -> "StaffUserSummary":
        """Build a safe API response schema from a StaffUserRecord."""
        return cls(
            user_id=record.user_id,
            full_name=record.full_name,
            email=record.email,
            username=record.username,
            phone=record.phone,
            is_active=record.is_active,
            roles=list(record.roles),
            created_at=record.created_at,
            last_login_at=record.last_login_at,
        )


class TokenResponse(BaseModel):
    """JWT access token and authenticated staff user profile returned by login."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(..., ge=1, description="Token lifetime in seconds.")
    expires_at: datetime
    user: StaffUserSummary


class LogoutResponse(BaseModel):
    """Confirmation payload returned when a staff access token is invalidated."""

    detail: str
    revoked: Literal[True] = True
