"""Pydantic v2 schemas for skill catalogue and technician-skill APIs (M5-02 / KAN-284)."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.repositories.skills import ProficiencyLevel, SkillRecord, TechnicianSkillRecord


class CreateSkillRequest(BaseModel):
    """Payload for Manager creation of a reusable technician skill."""

    model_config = ConfigDict(extra="forbid")

    skill_name: str = Field(..., min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("skill_name")
    @classmethod
    def validate_skill_name(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("skill_name must be at least 2 characters.")
        return stripped

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class UpdateSkillRequest(BaseModel):
    """Payload for updating a skill catalogue entry."""

    model_config = ConfigDict(extra="forbid")

    skill_name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("skill_name")
    @classmethod
    def validate_skill_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if len(stripped) < 2:
            raise ValueError("skill_name must be at least 2 characters.")
        return stripped

    @field_validator("description")
    @classmethod
    def normalize_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None


class SkillResponse(BaseModel):
    """API representation of a skill in the catalogue."""

    skill_id: UUID
    skill_name: str
    description: str | None = None

    @classmethod
    def from_record(cls, record: SkillRecord) -> "SkillResponse":
        return cls(
            skill_id=record.skill_id,
            skill_name=record.skill_name,
            description=record.description,
        )


class AssignTechnicianSkillRequest(BaseModel):
    """Payload for associating a skill with a technician profile."""

    model_config = ConfigDict(extra="forbid")

    skill_id: UUID
    proficiency_level: ProficiencyLevel = Field(default=ProficiencyLevel.INTERMEDIATE)


class UpdateTechnicianSkillRequest(BaseModel):
    """Payload for updating a technician's proficiency level for a skill."""

    model_config = ConfigDict(extra="forbid")

    proficiency_level: ProficiencyLevel


class TechnicianSkillResponse(BaseModel):
    """API representation of a technician-skill association."""

    technician_id: UUID
    skill_id: UUID
    skill_name: str
    description: str | None = None
    proficiency_level: ProficiencyLevel

    @classmethod
    def from_record(cls, record: TechnicianSkillRecord) -> "TechnicianSkillResponse":
        return cls(
            technician_id=record.technician_id,
            skill_id=record.skill_id,
            skill_name=record.skill_name,
            description=record.description,
            proficiency_level=record.proficiency_level,
        )
