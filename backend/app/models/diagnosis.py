"""Technician diagnosis ORM model (M4-05)."""

from app.db.base import Base
from app.models import domain


class Diagnosis(Base):
    """What a technician found, recommended or did on a job. Not automated fault diagnosis."""

    __table__ = domain.diagnosis
