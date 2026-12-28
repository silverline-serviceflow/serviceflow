"""Service job persistence and lookup queries."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.domain import payment, technician, technician_assignment
from app.models.job_handover import JobHandover
from app.models.job_status_history import JobStatusHistory
from app.models.service_job import JobStatus, ServiceJob, job_number_seq
from app.models.service_request import ServiceCategory, ServiceRequest
from app.repositories.service_request import matches_request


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
        """Load the latest row and lock it until the transaction ends.

        ``key_share`` lets other tables still reference the job. Without it, closing a job
        can deadlock with a parts return, which locks the part before referencing the job.
        """
        return self._session.get(
            ServiceJob, job_id, with_for_update={"key_share": True}, populate_existing=True
        )

    def get_handover(self, job_id: UUID) -> JobHandover | None:
        return self._session.scalar(select(JobHandover).where(JobHandover.job_id == job_id))

    def total_paid(self, job_id: UUID) -> Decimal:
        """Return the sum of a job's completed payments."""
        total = self._session.scalar(
            select(func.sum(payment.c.amount)).where(
                payment.c.job_id == job_id, payment.c.payment_status == "COMPLETED"
            )
        )
        return total or Decimal(0)

    def assigned_technician_id(self, job_id: UUID, user_id: UUID) -> UUID | None:
        """Return a staff user's technician ID if they are actively assigned to a job."""
        return self._session.scalar(
            select(technician.c.technician_id)
            .join(
                technician_assignment,
                technician_assignment.c.technician_id == technician.c.technician_id,
            )
            .where(
                technician_assignment.c.job_id == job_id,
                technician_assignment.c.assignment_status == "ACTIVE",
                technician.c.user_id == user_id,
            )
        )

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

    def list_for_requests(self, request_ids: list[UUID]) -> list[ServiceJob]:
        """Return every job created from these requests, newest first."""
        return list(
            self._session.scalars(
                select(ServiceJob)
                .where(ServiceJob.request_id.in_(request_ids))
                .order_by(ServiceJob.received_at.desc(), ServiceJob.job_id)
            )
        )

    def search(
        self,
        *,
        query: str | None = None,
        request_id: UUID | None = None,
        technician_id: UUID | None = None,
        status: JobStatus | None = None,
        job_type: ServiceCategory | None = None,
        received_from: datetime | None = None,
        received_before: datetime | None = None,
        offset: int,
        limit: int,
    ) -> tuple[list[ServiceJob], int]:
        """Return one page of matching jobs, newest first, and the total match count."""
        conditions = []
        if query:
            requests = select(ServiceRequest.request_id).where(matches_request(query))
            conditions.append(
                or_(
                    ServiceJob.job_number.icontains(query, autoescape=True),
                    ServiceJob.request_id.in_(requests),
                )
            )
        if request_id is not None:
            conditions.append(ServiceJob.request_id == request_id)
        if technician_id is not None:
            # Finished assignments count, so a technician's past jobs stay findable.
            conditions.append(
                ServiceJob.job_id.in_(
                    select(technician_assignment.c.job_id).where(
                        technician_assignment.c.technician_id == technician_id,
                        technician_assignment.c.assignment_status != "CANCELLED",
                    )
                )
            )
        if status is not None:
            conditions.append(ServiceJob.current_status == status)
        if job_type is not None:
            conditions.append(ServiceJob.job_type == job_type)
        if received_from is not None:
            conditions.append(ServiceJob.received_at >= received_from)
        if received_before is not None:
            conditions.append(ServiceJob.received_at < received_before)

        total = self._session.scalar(select(func.count(ServiceJob.job_id)).where(*conditions))
        jobs = self._session.scalars(
            select(ServiceJob)
            .where(*conditions)
            .order_by(ServiceJob.received_at.desc(), ServiceJob.job_id)
            .offset(offset)
            .limit(limit)
        )
        return list(jobs), total or 0
