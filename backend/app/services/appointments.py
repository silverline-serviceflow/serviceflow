"""Business logic for field-service appointment scheduling (M5-05 / KAN-287)."""

from datetime import UTC, datetime
from uuid import UUID

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.service_job import JobStatus
from app.repositories.appointments import (
    AppointmentRecord,
    AppointmentRepository,
    CustomerConfirmationStatus,
    JobLookupGateway,
    VisitStatus,
)
from app.repositories.availability import AvailabilityRepository
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.repositories.technicians import EmploymentStatus, TechnicianRepository

_TERMINAL_JOB_STATUSES = frozenset({JobStatus.COMPLETED, JobStatus.CANCELLED, JobStatus.CLOSED})
_TERMINAL_VISIT_STATUSES = frozenset(
    {VisitStatus.COMPLETED, VisitStatus.CANCELLED, VisitStatus.MISSED}
)
_RESCHEDULABLE_VISIT_STATUSES = frozenset({VisitStatus.SCHEDULED, VisitStatus.CONFIRMED})
_VISIT_TRANSITIONS: dict[VisitStatus, frozenset[VisitStatus]] = {
    VisitStatus.SCHEDULED: frozenset(
        {
            VisitStatus.CONFIRMED,
            VisitStatus.IN_PROGRESS,
            VisitStatus.CANCELLED,
            VisitStatus.MISSED,
        }
    ),
    VisitStatus.CONFIRMED: frozenset(
        {VisitStatus.IN_PROGRESS, VisitStatus.CANCELLED, VisitStatus.MISSED}
    ),
    VisitStatus.IN_PROGRESS: frozenset({VisitStatus.COMPLETED, VisitStatus.CANCELLED}),
    VisitStatus.COMPLETED: frozenset(),
    VisitStatus.CANCELLED: frozenset(),
    VisitStatus.MISSED: frozenset(),
}


class AppointmentService:
    """Authorized operations for scheduling, confirming, rescheduling, and cancelling visits."""

    def __init__(
        self,
        appointment_repo: AppointmentRepository,
        technician_repo: TechnicianRepository,
        job_gateway: JobLookupGateway,
        *,
        availability_repo: AvailabilityRepository | None = None,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._appointments = appointment_repo
        self._technicians = technician_repo
        self._jobs = job_gateway
        self._availability = availability_repo
        self._audit_repo = audit_repo

    def _require_active_technician(self, technician_id: UUID) -> None:
        tech = self._technicians.get_by_id(technician_id)
        if tech is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        if tech.employment_status != EmploymentStatus.ACTIVE:
            raise BusinessRuleError(
                "Only ACTIVE technicians can be scheduled for appointments.",
                code="TECHNICIAN_NOT_ACTIVE",
            )

    def _require_schedulable_job(self, job_id: UUID) -> None:
        status = self._jobs.get_job_status(job_id)
        if status is None:
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
        if status in _TERMINAL_JOB_STATUSES:
            raise BusinessRuleError(
                f"Cannot schedule an appointment for a job in status {status}.",
                code="INVALID_JOB_STATUS",
            )

    @staticmethod
    def _validate_schedule_range(scheduled_start: datetime, scheduled_end: datetime) -> None:
        if scheduled_start >= scheduled_end:
            raise BusinessRuleError(
                "scheduled_start must be earlier than scheduled_end.",
                code="INVALID_SCHEDULE_RANGE",
            )

    @staticmethod
    def _validate_actual_range(
        actual_start: datetime | None,
        actual_end: datetime | None,
    ) -> None:
        if actual_end is not None and (actual_start is None or actual_end < actual_start):
            raise BusinessRuleError(
                "actual_end requires actual_start and cannot be earlier than actual_start.",
                code="INVALID_ACTUAL_TIME_RANGE",
            )

    def _ensure_within_availability(
        self,
        technician_id: UUID,
        scheduled_start: datetime,
        scheduled_end: datetime,
    ) -> None:
        if self._availability is None:
            return
        start_utc = scheduled_start.astimezone(UTC)
        end_utc = scheduled_end.astimezone(UTC)
        if start_utc.date() != end_utc.date():
            raise BusinessRuleError(
                "Availability check requires an appointment within a single UTC calendar date.",
                code="CROSS_DAY_AVAILABILITY_CHECK",
            )
        target_date = start_utc.date()
        req_start = start_utc.timetz().replace(tzinfo=None)
        req_end = end_utc.timetz().replace(tzinfo=None)
        windows = self._availability.list_for_technician(
            technician_id,
            day_of_week=target_date.weekday(),
            active_on=target_date,
        )
        covering = [w for w in windows if w.start_time < req_end and req_start < w.end_time]
        covered_until = req_start
        for window in sorted(covering, key=lambda w: w.start_time):
            if window.start_time > covered_until:
                break
            if window.end_time > covered_until:
                covered_until = window.end_time
            if covered_until >= req_end:
                return
        raise BusinessRuleError(
            "Technician is not available during the requested appointment window.",
            code="TECHNICIAN_UNAVAILABLE",
        )

    def create_appointment(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID,
        technician_id: UUID,
        scheduled_start: datetime,
        scheduled_end: datetime,
        customer_confirmation_status: CustomerConfirmationStatus = (
            CustomerConfirmationStatus.PENDING
        ),
        outcome_notes: str | None = None,
        enforce_availability: bool = False,
        client_ip: str | None = None,
    ) -> AppointmentRecord:
        """Create a conflict-free appointment for an active technician and non-closed job."""
        self._require_schedulable_job(job_id)
        self._require_active_technician(technician_id)
        self._validate_schedule_range(scheduled_start, scheduled_end)
        if enforce_availability:
            self._ensure_within_availability(technician_id, scheduled_start, scheduled_end)

        created = self._appointments.create(
            job_id=job_id,
            technician_id=technician_id,
            scheduled_by_user_id=actor.user_id,
            scheduled_start=scheduled_start,
            scheduled_end=scheduled_end,
            visit_status=VisitStatus.SCHEDULED,
            customer_confirmation_status=customer_confirmation_status,
            outcome_notes=outcome_notes,
        )
        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="APPOINTMENT_CREATED",
                entity_type="appointment",
                entity_id=created.appointment_id,
                new_values={
                    "job_id": str(job_id),
                    "technician_id": str(technician_id),
                    "scheduled_start": created.scheduled_start.isoformat(),
                    "scheduled_end": created.scheduled_end.isoformat(),
                    "visit_status": created.visit_status.value,
                    "customer_confirmation_status": created.customer_confirmation_status.value,
                },
                ip_address=client_ip,
            )
        return created

    def get_appointment(self, appointment_id: UUID) -> AppointmentRecord:
        """Fetch a single appointment or raise 404."""
        record = self._appointments.get_by_id(appointment_id)
        if record is None:
            raise NotFoundError("Appointment not found.", code="APPOINTMENT_NOT_FOUND")
        return record

    def list_appointments(
        self,
        *,
        job_id: UUID | None = None,
        technician_id: UUID | None = None,
        visit_status: VisitStatus | None = None,
        customer_confirmation_status: CustomerConfirmationStatus | None = None,
        scheduled_from: datetime | None = None,
        scheduled_to: datetime | None = None,
    ) -> list[AppointmentRecord]:
        """List appointments matching optional filters."""
        if (
            scheduled_from is not None
            and scheduled_to is not None
            and scheduled_from >= scheduled_to
        ):
            raise BusinessRuleError(
                "scheduled_from must be earlier than scheduled_to.",
                code="INVALID_SCHEDULE_RANGE",
            )
        return self._appointments.list_appointments(
            job_id=job_id,
            technician_id=technician_id,
            visit_status=visit_status,
            customer_confirmation_status=customer_confirmation_status,
            scheduled_from=scheduled_from,
            scheduled_to=scheduled_to,
        )

    def list_technician_appointments(
        self,
        technician_id: UUID,
        *,
        visit_status: VisitStatus | None = None,
    ) -> list[AppointmentRecord]:
        """List appointments for an existing technician profile."""
        if self._technicians.get_by_id(technician_id) is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")
        return self._appointments.list_appointments(
            technician_id=technician_id,
            visit_status=visit_status,
        )

    def update_appointment(
        self,
        *,
        actor: StaffUserRecord,
        appointment_id: UUID,
        update_technician_id: bool = False,
        technician_id: UUID | None = None,
        update_scheduled_start: bool = False,
        scheduled_start: datetime | None = None,
        update_scheduled_end: bool = False,
        scheduled_end: datetime | None = None,
        update_actual_start: bool = False,
        actual_start: datetime | None = None,
        update_actual_end: bool = False,
        actual_end: datetime | None = None,
        update_visit_status: bool = False,
        visit_status: VisitStatus | None = None,
        update_customer_confirmation_status: bool = False,
        customer_confirmation_status: CustomerConfirmationStatus | None = None,
        update_outcome_notes: bool = False,
        outcome_notes: str | None = None,
        enforce_availability: bool = False,
        client_ip: str | None = None,
    ) -> AppointmentRecord:
        """Reschedule, confirm, transition status, or update notes on an active appointment."""
        if not any(
            (
                update_technician_id,
                update_scheduled_start,
                update_scheduled_end,
                update_actual_start,
                update_actual_end,
                update_visit_status,
                update_customer_confirmation_status,
                update_outcome_notes,
            )
        ):
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="EMPTY_UPDATE",
            )

        previous = self.get_appointment(appointment_id)
        if previous.visit_status in _TERMINAL_VISIT_STATUSES:
            raise BusinessRuleError(
                f"An appointment in status {previous.visit_status} cannot be modified.",
                code="INVALID_VISIT_STATUS",
            )

        if update_technician_id and technician_id is None:
            raise BusinessRuleError("technician_id cannot be cleared.", code="TECHNICIAN_NOT_FOUND")
        if update_scheduled_start and scheduled_start is None:
            raise BusinessRuleError(
                "scheduled_start cannot be cleared.", code="INVALID_SCHEDULE_RANGE"
            )
        if update_scheduled_end and scheduled_end is None:
            raise BusinessRuleError(
                "scheduled_end cannot be cleared.", code="INVALID_SCHEDULE_RANGE"
            )
        if update_visit_status and visit_status is None:
            raise BusinessRuleError("visit_status cannot be cleared.", code="INVALID_VISIT_STATUS")
        if update_customer_confirmation_status and customer_confirmation_status is None:
            raise BusinessRuleError(
                "customer_confirmation_status cannot be cleared.",
                code="INVALID_CONFIRMATION_STATUS",
            )

        is_rescheduling = update_technician_id or update_scheduled_start or update_scheduled_end
        if is_rescheduling and previous.visit_status not in _RESCHEDULABLE_VISIT_STATUSES:
            raise BusinessRuleError(
                f"Cannot reschedule an appointment in status {previous.visit_status}.",
                code="INVALID_VISIT_STATUS",
            )

        merged_tech = (
            technician_id
            if update_technician_id and technician_id is not None
            else previous.technician_id
        )
        if update_technician_id:
            self._require_active_technician(merged_tech)

        merged_start = (
            scheduled_start
            if update_scheduled_start and scheduled_start is not None
            else previous.scheduled_start
        )
        merged_end = (
            scheduled_end
            if update_scheduled_end and scheduled_end is not None
            else previous.scheduled_end
        )
        merged_actual_start = actual_start if update_actual_start else previous.actual_start
        merged_actual_end = actual_end if update_actual_end else previous.actual_end
        merged_status = (
            visit_status
            if update_visit_status and visit_status is not None
            else previous.visit_status
        )
        merged_confirmation = (
            customer_confirmation_status
            if update_customer_confirmation_status and customer_confirmation_status is not None
            else previous.customer_confirmation_status
        )
        merged_notes = outcome_notes if update_outcome_notes else previous.outcome_notes

        if update_visit_status and merged_status != previous.visit_status:
            if merged_status not in _VISIT_TRANSITIONS[previous.visit_status]:
                raise BusinessRuleError(
                    f"Cannot transition appointment from {previous.visit_status} "
                    f"to {merged_status}.",
                    code="INVALID_VISIT_STATUS",
                )

        self._validate_schedule_range(merged_start, merged_end)
        self._validate_actual_range(merged_actual_start, merged_actual_end)
        if enforce_availability:
            self._ensure_within_availability(merged_tech, merged_start, merged_end)

        updated = self._appointments.update(
            appointment_id,
            technician_id=merged_tech,
            scheduled_start=merged_start,
            scheduled_end=merged_end,
            actual_start=merged_actual_start,
            actual_end=merged_actual_end,
            visit_status=merged_status,
            customer_confirmation_status=merged_confirmation,
            outcome_notes=merged_notes,
        )
        if updated is None:
            raise NotFoundError("Appointment not found.", code="APPOINTMENT_NOT_FOUND")

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="APPOINTMENT_UPDATED",
                entity_type="appointment",
                entity_id=appointment_id,
                old_values={
                    "technician_id": str(previous.technician_id),
                    "scheduled_start": previous.scheduled_start.isoformat(),
                    "scheduled_end": previous.scheduled_end.isoformat(),
                    "visit_status": previous.visit_status.value,
                    "customer_confirmation_status": previous.customer_confirmation_status.value,
                },
                new_values={
                    "technician_id": str(updated.technician_id),
                    "scheduled_start": updated.scheduled_start.isoformat(),
                    "scheduled_end": updated.scheduled_end.isoformat(),
                    "visit_status": updated.visit_status.value,
                    "customer_confirmation_status": updated.customer_confirmation_status.value,
                },
                ip_address=client_ip,
            )
        return updated
