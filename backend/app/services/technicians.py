"""Business logic for technician profile management (M5-01 / KAN-283)."""

import logging
from datetime import date
from typing import cast
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.core.rbac import StaffRole
from app.repositories.staff_users import (
    AuditLogRepository,
    SortDirection,
    StaffUserRecord,
    StaffUserRepository,
)
from app.repositories.technicians import (
    EmploymentStatus,
    TechnicianRecord,
    TechnicianRepository,
    TechnicianSortField,
)

logger = logging.getLogger(__name__)


class TechnicianService:
    """Manager-authorized operations for creating, viewing, and updating technician profiles."""

    def __init__(
        self,
        technician_repo: TechnicianRepository,
        user_repo: StaffUserRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._technician_repo = technician_repo
        self._user_repo = user_repo
        self._audit_repo = audit_repo

    def create_technician(
        self,
        *,
        actor: StaffUserRecord,
        user_id: UUID,
        employee_code: str | None = None,
        employment_status: EmploymentStatus = EmploymentStatus.ACTIVE,
        joined_at: date | None = None,
        client_ip: str | None = None,
    ) -> TechnicianRecord:
        """Create a technician profile linked to an active staff user with TECHNICIAN role."""
        staff_user = self._user_repo.get_by_id(user_id)
        if staff_user is None:
            raise NotFoundError("Referenced staff user not found.", code="USER_NOT_FOUND")
        if not staff_user.is_active:
            raise BusinessRuleError(
                "Cannot create a technician profile for an inactive staff user.",
                code="INACTIVE_STAFF_USER",
            )
        if StaffRole.TECHNICIAN not in staff_user.roles:
            raise BusinessRuleError(
                "Referenced staff user must hold the TECHNICIAN role.",
                code="USER_MISSING_TECHNICIAN_ROLE",
            )
        if self._technician_repo.get_by_user_id(user_id) is not None:
            raise ConflictError(
                "A technician profile already exists for this staff user.",
                code="DUPLICATE_TECHNICIAN_PROFILE",
            )

        if employee_code is None:
            resolved_code = self._technician_repo.next_employee_code()
        else:
            resolved_code = employee_code.strip().upper()
            if self._technician_repo.get_by_employee_code(resolved_code) is not None:
                raise ConflictError(
                    "A technician with this employee code already exists.",
                    code="DUPLICATE_EMPLOYEE_CODE",
                )

        created = self._technician_repo.create(
            user_id=user_id,
            employee_code=resolved_code,
            employment_status=employment_status,
            joined_at=joined_at,
        )

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_PROFILE_CREATED",
                entity_type="technician",
                entity_id=created.technician_id,
                new_values={
                    "user_id": str(created.user_id),
                    "employee_code": created.employee_code,
                    "employment_status": created.employment_status.value,
                    "joined_at": created.joined_at.isoformat() if created.joined_at else None,
                },
                ip_address=client_ip,
            )

        logger.info(
            "Technician profile created: technician_id=%s user_id=%s employee_code=%s actor=%s",
            created.technician_id,
            created.user_id,
            created.employee_code,
            actor.user_id,
        )
        return created

    def list_technicians(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: str = "employee_code",
        sort_order: str = "asc",
        employment_status: EmploymentStatus | None = None,
        search: str | None = None,
    ) -> tuple[list[TechnicianRecord], int]:
        """Return a paginated, sorted, and filtered list of technician profiles."""
        return self._technician_repo.list_technicians(
            page=page,
            page_size=page_size,
            sort_by=cast(TechnicianSortField, sort_by),
            sort_order=cast(SortDirection, sort_order),
            employment_status=employment_status,
            search=search,
        )

    def get_technician(self, technician_id: UUID) -> TechnicianRecord:
        """Retrieve a single technician profile by UUID."""
        record = self._technician_repo.get_by_id(technician_id)
        if record is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        return record

    def get_technician_by_user_id(self, user_id: UUID) -> TechnicianRecord:
        """Retrieve a technician profile by its linked staff `user_id`."""
        record = self._technician_repo.get_by_user_id(user_id)
        if record is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        return record

    def update_technician(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID,
        update_employee_code: bool = False,
        employee_code: str | None = None,
        update_employment_status: bool = False,
        employment_status: EmploymentStatus | None = None,
        update_joined_at: bool = False,
        joined_at: date | None = None,
        client_ip: str | None = None,
    ) -> TechnicianRecord:
        """Update mutable fields on an existing technician profile."""
        if not (update_employee_code or update_employment_status or update_joined_at):
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="EMPTY_UPDATE",
            )
        if update_employee_code and employee_code is None:
            raise BusinessRuleError(
                "employee_code cannot be cleared.",
                code="INVALID_EMPLOYEE_CODE",
            )
        if update_employment_status and employment_status is None:
            raise BusinessRuleError(
                "employment_status cannot be cleared.",
                code="INVALID_EMPLOYMENT_STATUS",
            )

        previous = self._technician_repo.get_by_id(technician_id)
        if previous is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")

        resolved_code: str | None = None
        if update_employee_code and employee_code is not None:
            resolved_code = employee_code.strip().upper()
            existing_code = self._technician_repo.get_by_employee_code(resolved_code)
            if existing_code is not None and existing_code.technician_id != technician_id:
                raise ConflictError(
                    "A technician with this employee code already exists.",
                    code="DUPLICATE_EMPLOYEE_CODE",
                )

        updated = self._technician_repo.update(
            technician_id,
            update_employee_code=update_employee_code,
            employee_code=resolved_code,
            update_employment_status=update_employment_status,
            employment_status=employment_status,
            update_joined_at=update_joined_at,
            joined_at=joined_at,
        )
        if updated is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_PROFILE_UPDATED",
                entity_type="technician",
                entity_id=technician_id,
                old_values={
                    "employee_code": previous.employee_code,
                    "employment_status": previous.employment_status.value,
                    "joined_at": previous.joined_at.isoformat() if previous.joined_at else None,
                },
                new_values={
                    "employee_code": updated.employee_code,
                    "employment_status": updated.employment_status.value,
                    "joined_at": updated.joined_at.isoformat() if updated.joined_at else None,
                },
                ip_address=client_ip,
            )

        logger.info(
            "Technician profile updated: technician_id=%s status=%s actor=%s",
            technician_id,
            updated.employment_status.value,
            actor.user_id,
        )
        return updated
