"""Final cost and handover of completed jobs."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.job_handover import JobHandover
from app.models.security import AuditLog
from app.models.service_job import JobStatus, ServiceJob
from app.repositories.service_job import ServiceJobRepository
from app.schemas.job_completion import HandoverCreate
from app.services.service_job import ServiceJobService


class JobCompletionService:
    """Records what is needed between completing and closing a job."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repository = ServiceJobRepository(session)
        self._jobs = ServiceJobService(session)

    def set_final_cost(self, job_id: UUID, final_cost: Decimal, user_id: UUID) -> ServiceJob:
        """Set or correct the final cost, keeping the old and new amounts in the audit log."""
        job = self._lock_completed(job_id)
        previous = job.final_cost
        if final_cost != previous:
            job.final_cost = final_cost
            self._session.add(
                AuditLog(
                    actor_user_id=user_id,
                    action_type="JOB_FINAL_COST_SET",
                    entity_type="service_job",
                    entity_id=job_id,
                    old_values={"final_cost": None if previous is None else f"{previous:.2f}"},
                    new_values={"final_cost": f"{final_cost:.2f}"},
                )
            )
            self._session.commit()
            self._session.refresh(job)
        return job

    def record_handover(self, job_id: UUID, data: HandoverCreate, user_id: UUID) -> JobHandover:
        """Record the single handover of a completed job."""
        self._lock_completed(job_id)
        if self._repository.get_handover(job_id) is not None:
            raise ConflictError(
                "The handover of this job is already recorded.", code="HANDOVER_ALREADY_RECORDED"
            )
        handover = JobHandover(
            job_id=job_id,
            recorded_by_user_id=user_id,
            handed_over_at=datetime.now(UTC),
            **data.model_dump(),
        )
        self._session.add(handover)
        self._session.commit()
        return handover

    def get_handover(self, job_id: UUID) -> JobHandover:
        """Return a job's handover or raise a safe not-found error."""
        self._jobs.get(job_id)
        handover = self._repository.get_handover(job_id)
        if handover is None:
            raise NotFoundError(
                "The handover of this job is not recorded yet.", code="HANDOVER_NOT_FOUND"
            )
        return handover

    def _lock_completed(self, job_id: UUID) -> ServiceJob:
        # The lock stops the job being closed while its details change.
        job = self._jobs.lock(job_id)
        if job.current_status != JobStatus.COMPLETED:
            raise BusinessRuleError(
                f"This is only possible for a completed job. This job is {job.current_status}.",
                code="JOB_NOT_COMPLETED",
            )
        return job
