"""Job handover ORM model (M4-07)."""

from enum import StrEnum

from app.db.base import Base
from app.models import domain


class HandoverOutcome(StrEnum):
    """Whether the customer's problem was solved."""

    RESOLVED = "RESOLVED"
    NOT_RESOLVED = "NOT_RESOLVED"


class JobHandover(Base):
    """Who received a finished job. Each job has at most one handover."""

    __table__ = domain.job_handover
