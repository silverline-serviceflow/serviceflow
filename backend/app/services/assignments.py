"""Business logic for technician job assignment workflow (M5-04 / KAN-286)."""

from datetime import UTC, datetime
from uuid import UUID

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.service_job import JobStatus
from app.repositories.assignments import (
    AssignmentRecord,
    AssignmentRepository,
    AssignmentRole,
    AssignmentStatus,
    JobWorkflowGateway,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.repositories.technicians import EmploymentStatus, TechnicianRepository

_ASSIGNABLE_JOB_STATUSES = {
    JobStatus.APPROVED,
    JobStatus.ASSIGNED,
    JobStatus.IN_PROGRESS,
    JobStatus.ON_HOLD,
}


class AssignmentService:
    """Manager-authorized operations for assigning and tracking technicians on service jobs."""

    def __init__(
        self,
        assignment_repo: AssignmentRepository,
        technician_repo: TechnicianRepository,
        job_gateway: JobWorkflowGateway,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._assignments = assignment_repo
        self._technicians = technician_repo
        self._jobs = job_gateway
        self._audit_repo = audit_repo

    def _require_active_technician(self, technician_id: UUID) -> None:
        tech = self._technicians.get_by_id(technician_id)
        if tech is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        if tech.employment_status != EmploymentStatus.ACTIVE:
            raise BusinessRuleError(
                "Only ACTIVE technicians can be assigned to jobs.",
                code="TECHNICIAN_NOT_ACTIVE",
            )

    def _require_job_exists(self, job_id: UUID) -> JobStatus:
        status = self._jobs.get_job_status(job_id)
        if status is None:
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
        return status

    def _lock_assignable_job(self, job_id: UUID) -> JobStatus:
        status = self._jobs.lock_job_status(job_id)
        if status is None:
            self._jobs.rollback()
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
        if status not in _ASSIGNABLE_JOB_STATUSES:
            self._jobs.rollback()
            raise BusinessRuleError(
                f"A job in status {status} cannot receive technician assignments. "
                "The job must be APPROVED first.",
                code="INVALID_JOB_STATUS",
            )
        return status

    def _require_job_assignment(self, job_id: UUID, assignment_id: UUID) -> AssignmentRecord:
        record = self._assignments.get_by_id(assignment_id)
        if record is None or record.job_id != job_id:
            self._jobs.rollback()
            raise NotFoundError("Technician assignment not found.", code="ASSIGNMENT_NOT_FOUND")
        return record

    def assign_technician(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID,
        technician_id: UUID,
        assignment_role: AssignmentRole = AssignmentRole.PRIMARY,
        change_note: str | None = None,
        client_ip: str | None = None,
    ) -> AssignmentRecord:
        """Assign an ACTIVE technician to an APPROVED or active job.

        When the job is `APPROVED`, transitions it to `ASSIGNED` via
        `ServiceJobService.change_status` in the same transaction so status history
        and the ACTIVE `technician_assignment` row commit atomically.
        """
        self._require_active_technician(technician_id)
        current_status = self._lock_assignable_job(job_id)

        try:
            created = self._assignments.create(
                job_id=job_id,
                technician_id=technician_id,
                assigned_by_user_id=actor.user_id,
                assignment_role=assignment_role,
                commit=False,
            )
            if current_status == JobStatus.APPROVED:
                self._jobs.mark_job_assigned(
                    job_id,
                    user_id=actor.user_id,
                    change_note=change_note,
                )
            else:
                self._jobs.commit()
        except Exception:
            self._jobs.rollback()
            raise

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_ASSIGNED",
                entity_type="technician_assignment",
                entity_id=created.assignment_id,
                new_values={
                    "job_id": str(job_id),
                    "technician_id": str(technician_id),
                    "assignment_role": created.assignment_role.value,
                    "assignment_status": created.assignment_status.value,
                    "job_status_transitioned": current_status == JobStatus.APPROVED,
                },
                ip_address=client_ip,
            )
        return created

    def list_job_assignments(
        self,
        job_id: UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        """List technician assignments for an existing service job."""
        self._require_job_exists(job_id)
        return self._assignments.list_for_job(job_id, assignment_status=assignment_status)

    def list_technician_assignments(
        self,
        technician_id: UUID,
        *,
        assignment_status: AssignmentStatus | None = None,
    ) -> list[AssignmentRecord]:
        """List job assignments for an existing technician profile."""
        if self._technicians.get_by_id(technician_id) is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        return self._assignments.list_for_technician(
            technician_id,
            assignment_status=assignment_status,
        )

    def update_assignment(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID,
        assignment_id: UUID,
        assignment_role: AssignmentRole | None = None,
        assignment_status: AssignmentStatus | None = None,
        client_ip: str | None = None,
    ) -> AssignmentRecord:
        """Update role or close an ACTIVE assignment (COMPLETED or CANCELLED)."""
        if assignment_role is None and assignment_status is None:
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="EMPTY_UPDATE",
            )

        if self._jobs.lock_job_status(job_id) is None:
            self._jobs.rollback()
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")

        previous = self._require_job_assignment(job_id, assignment_id)
        if previous.assignment_status != AssignmentStatus.ACTIVE:
            self._jobs.rollback()
            raise BusinessRuleError(
                f"An assignment in status {previous.assignment_status} cannot be modified.",
                code="INVALID_ASSIGNMENT_STATUS",
            )

        unassigned_at: datetime | None = None
        if assignment_status in (AssignmentStatus.COMPLETED, AssignmentStatus.CANCELLED):
            unassigned_at = datetime.now(UTC)

        try:
            updated = self._assignments.update(
                assignment_id,
                assignment_role=assignment_role,
                assignment_status=assignment_status,
                unassigned_at=unassigned_at,
                commit=False,
            )
            if updated is None:
                self._jobs.rollback()
                raise NotFoundError(
                    "Technician assignment not found.",
                    code="ASSIGNMENT_NOT_FOUND",
                )
            self._jobs.commit()
        except Exception:
            self._jobs.rollback()
            raise

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_ASSIGNMENT_UPDATED",
                entity_type="technician_assignment",
                entity_id=assignment_id,
                old_values={
                    "assignment_role": previous.assignment_role.value,
                    "assignment_status": previous.assignment_status.value,
                    "unassigned_at": (
                        previous.unassigned_at.isoformat() if previous.unassigned_at else None
                    ),
                },
                new_values={
                    "assignment_role": updated.assignment_role.value,
                    "assignment_status": updated.assignment_status.value,
                    "unassigned_at": (
                        updated.unassigned_at.isoformat() if updated.unassigned_at else None
                    ),
                },
                ip_address=client_ip,
            )
        return updated

    def reassign_assignment(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID,
        assignment_id: UUID,
        new_technician_id: UUID,
        assignment_role: AssignmentRole | None = None,
        client_ip: str | None = None,
    ) -> AssignmentRecord:
        """Atomically cancel an ACTIVE assignment and assign a different ACTIVE technician."""
        self._require_active_technician(new_technician_id)
        self._lock_assignable_job(job_id)

        previous = self._require_job_assignment(job_id, assignment_id)
        if previous.assignment_status != AssignmentStatus.ACTIVE:
            self._jobs.rollback()
            raise BusinessRuleError(
                f"Only ACTIVE assignments can be reassigned (got {previous.assignment_status}).",
                code="INVALID_ASSIGNMENT_STATUS",
            )
        if previous.technician_id == new_technician_id:
            self._jobs.rollback()
            raise BusinessRuleError(
                "Replacement technician must be different from the currently assigned technician.",
                code="SAME_TECHNICIAN_REASSIGN",
            )

        try:
            result = self._assignments.reassign(
                assignment_id,
                new_technician_id=new_technician_id,
                assigned_by_user_id=actor.user_id,
                assignment_role=assignment_role,
                commit=False,
            )
            if result is None:
                self._jobs.rollback()
                raise NotFoundError(
                    "Technician assignment not found.",
                    code="ASSIGNMENT_NOT_FOUND",
                )
            cancelled, replacement = result
            self._jobs.commit()
        except Exception:
            self._jobs.rollback()
            raise

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_REASSIGNED",
                entity_type="technician_assignment",
                entity_id=replacement.assignment_id,
                old_values={
                    "previous_assignment_id": str(cancelled.assignment_id),
                    "previous_technician_id": str(cancelled.technician_id),
                    "assignment_status": cancelled.assignment_status.value,
                },
                new_values={
                    "job_id": str(job_id),
                    "technician_id": str(replacement.technician_id),
                    "assignment_role": replacement.assignment_role.value,
                    "assignment_status": replacement.assignment_status.value,
                },
                ip_address=client_ip,
            )
        return replacement
