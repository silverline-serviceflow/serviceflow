"""Job status history ORM model (M4-06)."""

from app.db.base import Base
from app.models import domain


class JobStatusHistory(Base):
    """One job status change. Rows are only ever added, never edited."""

    __table__ = domain.job_status_history
