"""Service job (job card) ORM model (M4-04)."""

from enum import StrEnum

from sqlalchemy import Sequence

from app.db.base import Base
from app.models import domain

# Created by migration 0002.
job_number_seq = Sequence("job_number_seq", metadata=Base.metadata)


class ServiceMode(StrEnum):
    """Where the work happens."""

    IN_STORE = "IN_STORE"
    ON_SITE = "ON_SITE"


class JobPriority(StrEnum):
    """How urgent the job is."""

    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    URGENT = "URGENT"


class JobStatus(StrEnum):
    """Service job lifecycle. ServiceJobService defines the allowed transitions."""

    CREATED = "CREATED"
    AWAITING_CUSTOMER_APPROVAL = "AWAITING_CUSTOMER_APPROVAL"
    APPROVED = "APPROVED"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    ON_HOLD = "ON_HOLD"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    CLOSED = "CLOSED"


class ServiceJob(Base):
    """An operational job card created from a service request."""

    __table__ = domain.service_job
