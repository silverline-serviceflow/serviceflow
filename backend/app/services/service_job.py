"""Service job business rules and transaction handling."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.job_status_history import JobStatusHistory
from app.models.service_job import JobStatus, ServiceJob
from app.repositories.service_job import ServiceJobRepository
from app.schemas.service_job import ServiceJobCreate
from app.services.service_request import ServiceRequestService


class ServiceJobService:
    """Coordinates job card creation and lookup."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._jobs = ServiceJobRepository(session)
        self._requests = ServiceRequestService(session)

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
        job = self._jobs.get(job_id)
        if job is None:
            raise NotFoundError(
                "Service job not found.",
                code="SERVICE_JOB_NOT_FOUND",
            )
        return job

    def list_for_request(
        self, request_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[ServiceJob], int]:
        """List the jobs created from an existing request."""
        self._requests.get(request_id)
        return self._jobs.list_for_request(
            request_id, offset=(page - 1) * page_size, limit=page_size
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
