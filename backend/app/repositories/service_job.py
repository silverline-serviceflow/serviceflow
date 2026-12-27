"""Service job persistence and lookup queries."""

from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models.domain import technician, technician_assignment
from app.models.job_status_history import JobStatusHistory
from app.models.service_job import ServiceJob, job_number_seq


class ServiceJobRepository:
    """Parameterized service job queries bound to one database session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def next_job_number(self) -> int:
        """Reserve the next job number, safely across concurrent requests."""
        return self._session.scalars(select(job_number_seq.next_value())).one()

    def add(self, job: ServiceJob) -> None:
        self._session.add(job)
        self._session.flush()

    def add_history(self, entry: JobStatusHistory) -> None:
        self._session.add(entry)

    def get(self, job_id: UUID) -> ServiceJob | None:
        return self._session.get(ServiceJob, job_id)

    def get_for_update(self, job_id: UUID) -> ServiceJob | None:
        """Load the latest row and lock it until the transaction ends."""
        return self._session.get(ServiceJob, job_id, with_for_update=True, populate_existing=True)

    def is_assigned_to(self, job_id: UUID, user_id: UUID) -> bool:
        """Return whether a staff user is a technician actively assigned to a job."""
        condition = (
            (technician_assignment.c.job_id == job_id)
            & (technician_assignment.c.assignment_status == "ACTIVE")
            & (technician_assignment.c.technician_id == technician.c.technician_id)
            & (technician.c.user_id == user_id)
        )
        return bool(self._session.scalar(select(exists().where(condition))))

    def list_history(
        self, job_id: UUID, *, offset: int, limit: int
    ) -> tuple[list[JobStatusHistory], int]:
        """Return one page of a job's status changes, newest first, and their total count."""
        condition = JobStatusHistory.job_id == job_id
        total = self._session.scalar(
            select(func.count(JobStatusHistory.history_id)).where(condition)
        )
        entries = self._session.scalars(
            select(JobStatusHistory)
            .where(condition)
            .order_by(JobStatusHistory.changed_at.desc(), JobStatusHistory.history_id)
            .offset(offset)
            .limit(limit)
        )
        return list(entries), total or 0

    def list_for_request(
        self, request_id: UUID, *, offset: int, limit: int
    ) -> tuple[list[ServiceJob], int]:
        """Return one page of a request's jobs, newest first, and their total count."""
        condition = ServiceJob.request_id == request_id
        total = self._session.scalar(select(func.count(ServiceJob.job_id)).where(condition))
        jobs = self._session.scalars(
            select(ServiceJob)
            .where(condition)
            .order_by(ServiceJob.received_at.desc(), ServiceJob.job_id)
            .offset(offset)
            .limit(limit)
        )
        return list(jobs), total or 0
