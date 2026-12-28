"""Pydantic v2 schemas for parts catalogue management (M6-01)."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CreatePartRequest(BaseModel):
    """Payload for creating a catalogue part."""

    model_config = ConfigDict(extra="forbid")

    sku: str = Field(..., min_length=1, max_length=40)
    part_name: str = Field(..., min_length=2, max_length=150)
    description: str | None = None
    unit_of_measure: str = Field(..., min_length=1, max_length=20)
    reorder_level: Decimal = Field(
        ...,
        ge=Decimal("0"),
        max_digits=12,
        decimal_places=3,
    )

    @field_validator("sku", "unit_of_measure")
    @classmethod
    def normalize_uppercase(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("part_name")
    @classmethod
    def normalize_part_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Part name must contain at least 2 characters.")
        return value

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class UpdatePartRequest(BaseModel):
    """Payload for updating an existing catalogue part."""

    model_config = ConfigDict(extra="forbid")

    sku: str | None = Field(default=None, min_length=1, max_length=40)
    part_name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = None
    unit_of_measure: str | None = Field(default=None, min_length=1, max_length=20)
    reorder_level: Decimal | None = Field(
        default=None,
        ge=Decimal("0"),
        max_digits=12,
        decimal_places=3,
    )
    is_active: bool | None = None

    @field_validator("sku", "unit_of_measure")
    @classmethod
    def normalize_uppercase(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip().upper()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("part_name")
    @classmethod
    def normalize_part_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Part name must contain at least 2 characters.")
        return value

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def validate_non_nullable_fields(self) -> "UpdatePartRequest":
        required_fields = {
            "sku",
            "part_name",
            "unit_of_measure",
            "reorder_level",
            "is_active",
        }

        for field in required_fields:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null.")

        return self


class PartResponse(BaseModel):
    """Public representation of a catalogue part."""

    part_id: UUID
    sku: str
    part_name: str
    description: str | None
    unit_of_measure: str
    reorder_level: Decimal
    is_active: bool
    created_at: datetime
