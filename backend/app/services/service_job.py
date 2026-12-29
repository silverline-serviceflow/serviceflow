"""Service job business rules and transaction handling."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.models.job_status_history import JobStatusHistory
from app.models.service_job import JobStatus, ServiceJob
from app.models.service_request import ServiceCategory
from app.repositories.diagnosis import DiagnosisRepository
from app.repositories.parts_reconciliation import SqlAlchemyPartsReconciliationRepository
from app.repositories.payments import get_completed_payment_total
from app.repositories.service_job import ServiceJobRepository
from app.schemas.service_job import JobStatusUpdate, ServiceJobCreate
from app.services.parts_reconciliation import PartsReconciliationService
from app.services.service_request import ServiceRequestService

# Agreed workflow: section 8.1 of the database design, plus CREATED to CANCELLED.
# Completed jobs cannot be reopened (SD-009).
_TRANSITIONS = {
    JobStatus.CREATED: {
        JobStatus.AWAITING_CUSTOMER_APPROVAL,
        JobStatus.APPROVED,
        JobStatus.CANCELLED,
    },
    JobStatus.AWAITING_CUSTOMER_APPROVAL: {JobStatus.APPROVED, JobStatus.CANCELLED},
    JobStatus.APPROVED: {JobStatus.ASSIGNED, JobStatus.CANCELLED},
    JobStatus.ASSIGNED: {JobStatus.IN_PROGRESS, JobStatus.CANCELLED},
    JobStatus.IN_PROGRESS: {JobStatus.ON_HOLD, JobStatus.COMPLETED},
    JobStatus.ON_HOLD: {JobStatus.IN_PROGRESS, JobStatus.CANCELLED},
    JobStatus.COMPLETED: {JobStatus.CLOSED},
    JobStatus.CANCELLED: set(),
    JobStatus.CLOSED: set(),
}
# Technicians report progress on their own jobs. Managers approve, cancel and close.
_TECHNICIAN_STATUSES = {JobStatus.IN_PROGRESS, JobStatus.ON_HOLD, JobStatus.COMPLETED}


class ServiceJobService:
    """Coordinates job card creation, status changes and lookup."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._jobs = ServiceJobRepository(session)
        self._diagnoses = DiagnosisRepository(session)
        self._requests = ServiceRequestService(session)
        self._parts = PartsReconciliationService(SqlAlchemyPartsReconciliationRepository(session))

    def create(
        self, request_id: UUID, data: ServiceJobCreate, created_by_user_id: UUID
    ) -> ServiceJob:
        """Create a job and mark its request converted in one transaction.

        A converted request can produce further jobs (proposed answer to SD-002).
        """
        self._requests.convert(request_id)
        job = ServiceJob(
            job_number=f"JOB-{self._jobs.next_job_number():06d}",
            request_id=request_id,
            created_by_user_id=created_by_user_id,
            current_status=JobStatus.CREATED,
            # Use the clock that validated the target, so the two can never conflict.
            received_at=datetime.now(UTC),
            **data.model_dump(),
        )
        if job.target_completion_at and job.target_completion_at < job.received_at:
            job.target_completion_at = job.received_at
        self._jobs.add(job)
        self._record(job, previous_status=None, user_id=created_by_user_id, at=job.received_at)
        self._session.commit()
        return job

    def get(self, job_id: UUID) -> ServiceJob:
        """Return a job or raise a safe not-found error."""
        return self._found(self._jobs.get(job_id))

    def change_status(
        self, job_id: UUID, data: JobStatusUpdate, user_id: UUID, *, assigned_only: bool
    ) -> ServiceJob:
        """Change a job's status and record who did it, in one transaction.

        Set ``assigned_only`` for technicians, who may only report progress on their own jobs.
        """
        job = self.lock(job_id)
        if assigned_only:
            self.require_assigned(job_id, user_id)
            if data.new_status not in _TECHNICIAN_STATUSES:
                raise ForbiddenError(
                    f"Only a manager can change a job to {data.new_status}.",
                    code="JOB_STATUS_NOT_PERMITTED",
                )

        previous_status = job.current_status
        if data.new_status not in _TRANSITIONS[JobStatus(previous_status)]:
            raise BusinessRuleError(
                f"A job that is {previous_status} cannot become {data.new_status}.",
                code="INVALID_JOB_STATUS",
            )
        if data.new_status == JobStatus.COMPLETED:
            self._check_can_complete(job)
        elif data.new_status == JobStatus.CLOSED:
            self._check_can_close(job)
        now = datetime.now(UTC)
        job.current_status = data.new_status
        if data.new_status == JobStatus.COMPLETED:
            job.completed_at = now
        self._record(
            job, previous_status=previous_status, user_id=user_id, at=now, note=data.change_note
        )
        self._session.commit()
        return job

    # Proposed completion and closing rules (M4-07), awaiting team confirmation.

    def _check_can_complete(self, job: ServiceJob) -> None:
        if not self._diagnoses.has_work_performed(job.job_id):
            raise BusinessRuleError(
                "Record the work performed before completing this job.", code="WORK_NOT_RECORDED"
            )

    def _check_can_close(self, job: ServiceJob) -> None:
        missing = []
        if job.final_cost is None:
            missing.append("the final cost is not set")
        elif (paid := get_completed_payment_total(self._session, job.job_id)) < job.final_cost:
            missing.append(f"{job.final_cost - paid:.2f} is still unpaid")
        if self._jobs.get_handover(job.job_id) is None:
            missing.append("the handover is not recorded")
        if missing:
            raise BusinessRuleError(
                f"This job cannot be closed: {'; '.join(missing)}.", code="JOB_NOT_READY_TO_CLOSE"
            )
        # Checked last because it locks the issued parts until the job is closed.
        self._parts.assert_job_reconciled_for_closure(job_id=job.job_id)

    def lock(self, job_id: UUID) -> ServiceJob:
        """Return a job and hold its row, so simultaneous changes apply one at a time."""
        return self._found(self._jobs.get_for_update(job_id))

    def require_assigned(self, job_id: UUID, user_id: UUID) -> UUID:
        """Return the user's technician ID, or refuse if the job is not assigned to them."""
        technician_id = self._jobs.assigned_technician_id(job_id, user_id)
        if technician_id is None:
            raise ForbiddenError("This job is not assigned to you.", code="JOB_NOT_ASSIGNED")
        return technician_id

    @staticmethod
    def _found(job: ServiceJob | None) -> ServiceJob:
        if job is None:
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
        return job

    def list_history(
        self, job_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[JobStatusHistory], int]:
        """List an existing job's status changes."""
        self.get(job_id)
        return self._jobs.list_history(job_id, offset=(page - 1) * page_size, limit=page_size)

    def list_for_request(
        self, request_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[ServiceJob], int]:
        """List the jobs created from an existing request."""
        self._requests.get(request_id)
        return self._jobs.search(
            request_id=request_id, offset=(page - 1) * page_size, limit=page_size
        )

    def search(
        self,
        *,
        query: str | None,
        status: JobStatus | None,
        job_type: ServiceCategory | None,
        technician_id: UUID | None,
        received_from: datetime | None,
        received_before: datetime | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ServiceJob], int]:
        """Search jobs by text and/or exact filters."""
        return self._jobs.search(
            query=query,
            status=status,
            job_type=job_type,
            technician_id=technician_id,
            received_from=received_from,
            received_before=received_before,
            offset=(page - 1) * page_size,
            limit=page_size,
        )

    def _record(
        self,
        job: ServiceJob,
        *,
        previous_status: str | None,
        user_id: UUID,
        at: datetime,
        note: str | None = None,
    ) -> None:
        # The service is the only writer of history. A database trigger would add duplicates.
        self._jobs.add_history(
            JobStatusHistory(
                job_id=job.job_id,
                changed_by_user_id=user_id,
                previous_status=previous_status,
                new_status=job.current_status,
                change_note=note,
                changed_at=at,
            )
        )
