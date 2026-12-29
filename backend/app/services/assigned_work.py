"""Business logic for technician assigned work queues & visit outcomes (M5-06 / KAN-288)."""

from datetime import datetime
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.models.service_job import JobStatus
from app.repositories.assigned_work import (
    AssignedJobItem,
    AssignedWorkRepository,
    TechnicianVisitItem,
    VisitOutcomeStatus,
)
from app.repositories.assignments import AssignmentStatus
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.repositories.technicians import TechnicianRepository

_OUTCOME_TRANSITIONS: dict[str, frozenset[VisitOutcomeStatus]] = {
    "SCHEDULED": frozenset(
        {
            VisitOutcomeStatus.IN_PROGRESS,
            VisitOutcomeStatus.COMPLETED,
            VisitOutcomeStatus.MISSED,
        }
    ),
    "CONFIRMED": frozenset(
        {
            VisitOutcomeStatus.IN_PROGRESS,
            VisitOutcomeStatus.COMPLETED,
            VisitOutcomeStatus.MISSED,
        }
    ),
    "IN_PROGRESS": frozenset({VisitOutcomeStatus.COMPLETED}),
}


class AssignedWorkService:
    """Strictly self-scoped operations for the authenticated technician."""

    def __init__(
        self,
        work_repo: AssignedWorkRepository,
        technician_repo: TechnicianRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._work = work_repo
        self._technicians = technician_repo
        self._audit_repo = audit_repo

    def _require_own_technician_id(self, actor: StaffUserRecord) -> UUID:
        profile = self._technicians.get_by_user_id(actor.user_id)
        if profile is None:
            raise NotFoundError(
                "No technician profile is linked to this staff account.",
                code="TECHNICIAN_NOT_FOUND",
            )
        return profile.technician_id

    def list_my_jobs(
        self,
        actor: StaffUserRecord,
        *,
        assignment_status: AssignmentStatus | None = AssignmentStatus.ACTIVE,
        job_status: JobStatus | None = None,
    ) -> list[AssignedJobItem]:
        """Return only jobs assigned to the signed-in technician."""
        technician_id = self._require_own_technician_id(actor)
        return self._work.list_assigned_jobs(
            technician_id,
            assignment_status=assignment_status,
            job_status=job_status,
        )

    def list_my_appointments(
        self,
        actor: StaffUserRecord,
        *,
        visit_status: str | None = None,
    ) -> list[TechnicianVisitItem]:
        """Return only appointments assigned to the signed-in technician."""
        technician_id = self._require_own_technician_id(actor)
        return self._work.list_technician_visits(technician_id, visit_status=visit_status)

    def record_visit_outcome(
        self,
        *,
        actor: StaffUserRecord,
        appointment_id: UUID,
        visit_status: VisitOutcomeStatus,
        actual_start: datetime | None = None,
        actual_end: datetime | None = None,
        outcome_notes: str | None = None,
        client_ip: str | None = None,
    ) -> TechnicianVisitItem:
        """Record actual visit timestamps, outcome status, and notes for own appointment."""
        technician_id = self._require_own_technician_id(actor)
        with self._work.atomic():
            try:
                previous = self._work.lock_visit_by_id(appointment_id)
                if previous is None:
                    raise NotFoundError("Appointment not found.", code="APPOINTMENT_NOT_FOUND")
                if previous.technician_id != technician_id:
                    raise ForbiddenError(
                        "You can only record outcomes for appointments assigned to you.",
                        code="VISIT_NOT_ASSIGNED",
                    )

                allowed = _OUTCOME_TRANSITIONS.get(previous.visit_status, frozenset())
                if visit_status not in allowed:
                    raise BusinessRuleError(
                        f"Cannot record outcome {visit_status} for an appointment in status "
                        f"{previous.visit_status}.",
                        code="INVALID_VISIT_STATUS",
                    )

                merged_start = actual_start if actual_start is not None else previous.actual_start
                merged_end = actual_end if actual_end is not None else previous.actual_end
                if merged_end is not None and (merged_start is None or merged_end < merged_start):
                    raise BusinessRuleError(
                        "actual_end requires actual_start and cannot be earlier than actual_start.",
                        code="INVALID_ACTUAL_TIME_RANGE",
                    )
                merged_notes = (
                    outcome_notes if outcome_notes is not None else previous.outcome_notes
                )

                updated = self._work.record_visit_outcome(
                    appointment_id,
                    visit_status=visit_status,
                    actual_start=merged_start,
                    actual_end=merged_end,
                    outcome_notes=merged_notes,
                )
                if updated is None:
                    raise NotFoundError("Appointment not found.", code="APPOINTMENT_NOT_FOUND")
            except Exception:
                self._work.rollback()
                raise

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="VISIT_OUTCOME_RECORDED",
                entity_type="appointment",
                entity_id=appointment_id,
                old_values={
                    "visit_status": previous.visit_status,
                    "actual_start": (
                        previous.actual_start.isoformat() if previous.actual_start else None
                    ),
                    "actual_end": previous.actual_end.isoformat() if previous.actual_end else None,
                },
                new_values={
                    "visit_status": updated.visit_status,
                    "actual_start": (
                        updated.actual_start.isoformat() if updated.actual_start else None
                    ),
                    "actual_end": updated.actual_end.isoformat() if updated.actual_end else None,
                    "outcome_notes": updated.outcome_notes,
                },
                ip_address=client_ip,
            )
        return updated
