"""Diagnosis business rules and transaction handling."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError
from app.models.diagnosis import Diagnosis
from app.models.service_job import JobStatus
from app.repositories.diagnosis import DiagnosisRepository
from app.schemas.diagnosis import DiagnosisCreate
from app.services.service_job import ServiceJobService

_FINISHED = {JobStatus.CANCELLED, JobStatus.CLOSED}


class DiagnosisService:
    """Coordinates technician findings on jobs. Corrections are added as new records."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._diagnoses = DiagnosisRepository(session)
        self._jobs = ServiceJobService(session)

    def create(self, job_id: UUID, data: DiagnosisCreate, user_id: UUID) -> Diagnosis:
        """Record findings under the signed-in technician's own profile."""
        # The lock stops a job being closed or cancelled while findings are added.
        job = self._jobs.lock(job_id)
        technician_id = self._jobs.require_assigned(job_id, user_id)
        if job.current_status in _FINISHED:
            raise BusinessRuleError(
                f"A diagnosis cannot be added to a job that is {job.current_status}.",
                code="JOB_FINISHED",
            )
        diagnosis = Diagnosis(
            job_id=job_id,
            technician_id=technician_id,
            diagnosed_at=datetime.now(UTC),
            **data.model_dump(),
        )
        self._diagnoses.add(diagnosis)
        self._session.commit()
        return diagnosis

    def list_for_job(
        self, job_id: UUID, user_id: UUID, *, assigned_only: bool, page: int, page_size: int
    ) -> tuple[list[Diagnosis], int]:
        """List a job's diagnoses. Set ``assigned_only`` for technicians."""
        self._jobs.get(job_id)
        if assigned_only:
            self._jobs.require_assigned(job_id, user_id)
        return self._diagnoses.list_for_job(job_id, offset=(page - 1) * page_size, limit=page_size)
