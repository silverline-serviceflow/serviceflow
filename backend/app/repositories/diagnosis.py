"""Diagnosis persistence and lookup queries."""

from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models.diagnosis import Diagnosis


class DiagnosisRepository:
    """Parameterized diagnosis queries bound to one database session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, diagnosis: Diagnosis) -> None:
        self._session.add(diagnosis)

    def has_work_performed(self, job_id: UUID) -> bool:
        """Return whether any diagnosis of a job says what work was done."""
        condition = (Diagnosis.job_id == job_id) & Diagnosis.work_performed.is_not(None)
        return bool(self._session.scalar(select(exists().where(condition))))

    def list_for_job(self, job_id: UUID, *, offset: int, limit: int) -> tuple[list[Diagnosis], int]:
        """Return one page of a job's diagnoses, newest first, and their total count."""
        condition = Diagnosis.job_id == job_id
        total = self._session.scalar(select(func.count(Diagnosis.diagnosis_id)).where(condition))
        diagnoses = self._session.scalars(
            select(Diagnosis)
            .where(condition)
            .order_by(Diagnosis.diagnosed_at.desc(), Diagnosis.diagnosis_id)
            .offset(offset)
            .limit(limit)
        )
        return list(diagnoses), total or 0
