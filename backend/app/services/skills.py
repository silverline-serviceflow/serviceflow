"""Business logic for skill catalogue and technician-skill associations (M5-02 / KAN-284)."""

import logging
from typing import cast
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.repositories.skills import (
    ProficiencyLevel,
    SkillRecord,
    SkillRepository,
    SkillSortField,
    TechnicianSkillRecord,
)
from app.repositories.staff_users import AuditLogRepository, SortDirection, StaffUserRecord
from app.repositories.technicians import TechnicianRecord, TechnicianRepository

logger = logging.getLogger(__name__)


class SkillService:
    """Manager-authorized operations for skills and technician-skill associations."""

    def __init__(
        self,
        skill_repo: SkillRepository,
        technician_repo: TechnicianRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._skill_repo = skill_repo
        self._technician_repo = technician_repo
        self._audit_repo = audit_repo

    def create_skill(
        self,
        *,
        actor: StaffUserRecord,
        skill_name: str,
        description: str | None = None,
        client_ip: str | None = None,
    ) -> SkillRecord:
        """Create a reusable skill entry enforcing case-insensitive uniqueness."""
        if self._skill_repo.get_by_name(skill_name) is not None:
            raise ConflictError(
                "A skill with this name already exists.",
                code="DUPLICATE_SKILL_NAME",
            )
        created = self._skill_repo.create(skill_name=skill_name, description=description)
        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="SKILL_CREATED",
                entity_type="skill",
                entity_id=created.skill_id,
                new_values={
                    "skill_name": created.skill_name,
                    "description": created.description,
                },
                ip_address=client_ip,
            )
        logger.info("Skill created: skill_id=%s actor=%s", created.skill_id, actor.user_id)
        return created

    def list_skills(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: str = "skill_name",
        sort_order: str = "asc",
        search: str | None = None,
    ) -> tuple[list[SkillRecord], int]:
        """Return a paginated, sorted, and filtered list of skills."""
        return self._skill_repo.list_skills(
            page=page,
            page_size=page_size,
            sort_by=cast(SkillSortField, sort_by),
            sort_order=cast(SortDirection, sort_order),
            search=search,
        )

    def get_skill(self, skill_id: UUID) -> SkillRecord:
        """Retrieve a single skill by UUID."""
        record = self._skill_repo.get_by_id(skill_id)
        if record is None:
            raise NotFoundError("Skill not found.", code="SKILL_NOT_FOUND")
        return record

    def update_skill(
        self,
        *,
        actor: StaffUserRecord,
        skill_id: UUID,
        update_skill_name: bool = False,
        skill_name: str | None = None,
        update_description: bool = False,
        description: str | None = None,
        client_ip: str | None = None,
    ) -> SkillRecord:
        """Update mutable fields on an existing skill catalogue entry."""
        if not (update_skill_name or update_description):
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="EMPTY_UPDATE",
            )
        if update_skill_name and skill_name is None:
            raise BusinessRuleError(
                "skill_name cannot be cleared.",
                code="INVALID_SKILL_NAME",
            )

        previous = self._skill_repo.get_by_id(skill_id)
        if previous is None:
            raise NotFoundError("Skill not found.", code="SKILL_NOT_FOUND")

        if update_skill_name and skill_name is not None:
            existing = self._skill_repo.get_by_name(skill_name)
            if existing is not None and existing.skill_id != skill_id:
                raise ConflictError(
                    "A skill with this name already exists.",
                    code="DUPLICATE_SKILL_NAME",
                )

        updated = self._skill_repo.update(
            skill_id,
            update_skill_name=update_skill_name,
            skill_name=skill_name,
            update_description=update_description,
            description=description,
        )
        if updated is None:
            raise NotFoundError("Skill not found.", code="SKILL_NOT_FOUND")

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="SKILL_UPDATED",
                entity_type="skill",
                entity_id=skill_id,
                old_values={
                    "skill_name": previous.skill_name,
                    "description": previous.description,
                },
                new_values={
                    "skill_name": updated.skill_name,
                    "description": updated.description,
                },
                ip_address=client_ip,
            )
        return updated

    def assign_skill_to_technician(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID,
        skill_id: UUID,
        proficiency_level: ProficiencyLevel,
        client_ip: str | None = None,
    ) -> TechnicianSkillRecord:
        """Associate a valid skill with a valid technician profile."""
        if self._technician_repo.get_by_id(technician_id) is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        if self._skill_repo.get_by_id(skill_id) is None:
            raise NotFoundError("Skill not found.", code="SKILL_NOT_FOUND")
        if self._skill_repo.get_technician_skill(technician_id, skill_id) is not None:
            raise ConflictError(
                "This skill is already assigned to the technician.",
                code="DUPLICATE_TECHNICIAN_SKILL",
            )

        record = self._skill_repo.assign_skill(
            technician_id=technician_id,
            skill_id=skill_id,
            proficiency_level=proficiency_level,
        )
        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_SKILL_ASSIGNED",
                entity_type="technician_skill",
                entity_id=technician_id,
                new_values={
                    "technician_id": str(technician_id),
                    "skill_id": str(skill_id),
                    "proficiency_level": record.proficiency_level.value,
                },
                ip_address=client_ip,
            )
        return record

    def update_technician_skill(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID,
        skill_id: UUID,
        proficiency_level: ProficiencyLevel,
        client_ip: str | None = None,
    ) -> TechnicianSkillRecord:
        """Update proficiency level on an existing technician-skill association."""
        if self._technician_repo.get_by_id(technician_id) is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        previous = self._skill_repo.get_technician_skill(technician_id, skill_id)
        if previous is None:
            raise NotFoundError(
                "Technician-skill association not found.",
                code="TECHNICIAN_SKILL_NOT_FOUND",
            )

        updated = self._skill_repo.update_technician_skill(
            technician_id=technician_id,
            skill_id=skill_id,
            proficiency_level=proficiency_level,
        )
        if updated is None:
            raise NotFoundError(
                "Technician-skill association not found.",
                code="TECHNICIAN_SKILL_NOT_FOUND",
            )

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_SKILL_UPDATED",
                entity_type="technician_skill",
                entity_id=technician_id,
                old_values={
                    "skill_id": str(skill_id),
                    "proficiency_level": previous.proficiency_level.value,
                },
                new_values={
                    "skill_id": str(skill_id),
                    "proficiency_level": updated.proficiency_level.value,
                },
                ip_address=client_ip,
            )
        return updated

    def remove_technician_skill(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID,
        skill_id: UUID,
        client_ip: str | None = None,
    ) -> None:
        """Remove a skill association from a technician."""
        if self._technician_repo.get_by_id(technician_id) is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        previous = self._skill_repo.get_technician_skill(technician_id, skill_id)
        if previous is None:
            raise NotFoundError(
                "Technician-skill association not found.",
                code="TECHNICIAN_SKILL_NOT_FOUND",
            )

        deleted = self._skill_repo.remove_technician_skill(
            technician_id=technician_id,
            skill_id=skill_id,
        )
        if not deleted:
            raise NotFoundError(
                "Technician-skill association not found.",
                code="TECHNICIAN_SKILL_NOT_FOUND",
            )

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_SKILL_REMOVED",
                entity_type="technician_skill",
                entity_id=technician_id,
                old_values={
                    "skill_id": str(skill_id),
                    "proficiency_level": previous.proficiency_level.value,
                },
                ip_address=client_ip,
            )

    def list_technician_skills(self, technician_id: UUID) -> list[TechnicianSkillRecord]:
        """List all skills associated with a valid technician."""
        if self._technician_repo.get_by_id(technician_id) is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        return self._skill_repo.list_technician_skills(technician_id)

    def list_technicians_by_skill(
        self,
        skill_id: UUID,
        *,
        active_only: bool = True,
    ) -> list[TechnicianRecord]:
        """List technicians holding a skill for assignment suitability checks."""
        if self._skill_repo.get_by_id(skill_id) is None:
            raise NotFoundError("Skill not found.", code="SKILL_NOT_FOUND")
        return self._skill_repo.list_technicians_by_skill(skill_id, active_only=active_only)
