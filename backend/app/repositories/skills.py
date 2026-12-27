"""Repository protocols and adapters for skill catalogue & technician-skill persistence (M5-02).

Maps directly to the approved `skill` and `technician_skill` tables in `app.models.domain`.
No schema or Alembic migration changes are required for M5-02.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal, Protocol

from sqlalchemy import RowMapping, and_, delete, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.models.domain import skill as skill_table
from app.models.domain import technician as technician_table
from app.models.domain import technician_skill as technician_skill_table
from app.models.security import AppUser
from app.repositories.staff_users import SortDirection
from app.repositories.technicians import (
    EmploymentStatus,
    TechnicianRecord,
    TechnicianRepository,
)

SkillSortField = Literal["skill_name"]


class ProficiencyLevel(StrEnum):
    """Allowed values for `technician_skill.proficiency_level` matching the DB CHECK constraint."""

    BEGINNER = "BEGINNER"
    INTERMEDIATE = "INTERMEDIATE"
    ADVANCED = "ADVANCED"
    EXPERT = "EXPERT"


@dataclass(frozen=True, slots=True)
class SkillRecord:
    """Domain record mirroring the `skill` catalogue table."""

    skill_id: uuid.UUID
    skill_name: str
    description: str | None


@dataclass(frozen=True, slots=True)
class TechnicianSkillRecord:
    """Domain record mirroring `technician_skill` joined with `skill` metadata."""

    technician_id: uuid.UUID
    skill_id: uuid.UUID
    proficiency_level: ProficiencyLevel
    skill_name: str
    description: str | None


class SkillRepository(Protocol):
    """Persistence contract for skills and technician-skill associations (M5-02)."""

    def get_by_id(self, skill_id: uuid.UUID) -> SkillRecord | None:
        """Fetch a skill by UUID."""

    def get_by_name(self, skill_name: str) -> SkillRecord | None:
        """Fetch a skill by case-insensitive `skill_name`."""

    def create(self, *, skill_name: str, description: str | None = None) -> SkillRecord:
        """Create a new skill enforcing case-insensitive uniqueness."""

    def update(
        self,
        skill_id: uuid.UUID,
        *,
        update_skill_name: bool = False,
        skill_name: str | None = None,
        update_description: bool = False,
        description: str | None = None,
    ) -> SkillRecord | None:
        """Update selected fields on an existing skill."""

    def list_skills(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: SkillSortField = "skill_name",
        sort_order: SortDirection = "asc",
        search: str | None = None,
    ) -> tuple[list[SkillRecord], int]:
        """Return a paginated, sorted, and filtered list of skills and total count."""

    def get_technician_skill(
        self,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
    ) -> TechnicianSkillRecord | None:
        """Fetch a specific technician-skill association."""

    def assign_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
        proficiency_level: ProficiencyLevel,
    ) -> TechnicianSkillRecord:
        """Associate a skill with a technician, rejecting duplicates."""

    def update_technician_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
        proficiency_level: ProficiencyLevel,
    ) -> TechnicianSkillRecord | None:
        """Update proficiency level on an existing technician-skill association."""

    def remove_technician_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
    ) -> bool:
        """Delete a technician-skill association. Returns True if deleted."""

    def list_technician_skills(self, technician_id: uuid.UUID) -> list[TechnicianSkillRecord]:
        """List all skills assigned to a technician ordered by skill name."""

    def list_technicians_by_skill(
        self,
        skill_id: uuid.UUID,
        *,
        active_only: bool = True,
    ) -> list[TechnicianRecord]:
        """Return technicians holding the specified skill for assignment suitability checks."""


def _normalize_name(name: str) -> str:
    return name.strip().lower()


class InMemorySkillRepository:
    """Thread-safe in-memory SkillRepository for isolated unit and API testing."""

    def __init__(self, technician_repo: TechnicianRepository | None = None) -> None:
        self._lock = threading.Lock()
        self._technician_repo = technician_repo
        self._skills: dict[uuid.UUID, SkillRecord] = {}
        self._by_name: dict[str, uuid.UUID] = {}
        self._links: dict[tuple[uuid.UUID, uuid.UUID], ProficiencyLevel] = {}

    def get_by_id(self, skill_id: uuid.UUID) -> SkillRecord | None:
        with self._lock:
            return self._skills.get(skill_id)

    def get_by_name(self, skill_name: str) -> SkillRecord | None:
        key = _normalize_name(skill_name)
        if not key:
            return None
        with self._lock:
            sid = self._by_name.get(key)
            return self._skills.get(sid) if sid is not None else None

    def create(self, *, skill_name: str, description: str | None = None) -> SkillRecord:
        cleaned_name = skill_name.strip()
        key = _normalize_name(cleaned_name)
        cleaned_desc = description.strip() if description and description.strip() else None
        with self._lock:
            if key in self._by_name:
                raise ConflictError(
                    "A skill with this name already exists.",
                    code="DUPLICATE_SKILL_NAME",
                )
            skill_id = uuid.uuid4()
            record = SkillRecord(
                skill_id=skill_id,
                skill_name=cleaned_name,
                description=cleaned_desc,
            )
            self._skills[skill_id] = record
            self._by_name[key] = skill_id
            return record

    def update(
        self,
        skill_id: uuid.UUID,
        *,
        update_skill_name: bool = False,
        skill_name: str | None = None,
        update_description: bool = False,
        description: str | None = None,
    ) -> SkillRecord | None:
        with self._lock:
            existing = self._skills.get(skill_id)
            if existing is None:
                return None

            new_name = existing.skill_name
            if update_skill_name and skill_name is not None:
                cleaned_name = skill_name.strip()
                new_key = _normalize_name(cleaned_name)
                owner_id = self._by_name.get(new_key)
                if owner_id is not None and owner_id != skill_id:
                    raise ConflictError(
                        "A skill with this name already exists.",
                        code="DUPLICATE_SKILL_NAME",
                    )
                self._by_name.pop(_normalize_name(existing.skill_name), None)
                self._by_name[new_key] = skill_id
                new_name = cleaned_name

            new_desc = existing.description
            if update_description:
                new_desc = description.strip() if description and description.strip() else None

            updated = replace(existing, skill_name=new_name, description=new_desc)
            self._skills[skill_id] = updated
            return updated

    def list_skills(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: SkillSortField = "skill_name",
        sort_order: SortDirection = "asc",
        search: str | None = None,
    ) -> tuple[list[SkillRecord], int]:
        with self._lock:
            records = list(self._skills.values())

        if search:
            term = search.strip().lower()
            if term:
                records = [
                    r
                    for r in records
                    if term in r.skill_name.lower()
                    or (r.description is not None and term in r.description.lower())
                ]

        reverse = sort_order == "desc"
        records.sort(key=lambda r: getattr(r, sort_by).lower(), reverse=reverse)
        total = len(records)
        offset = (page - 1) * page_size
        return records[offset : offset + page_size], total

    def get_technician_skill(
        self,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
    ) -> TechnicianSkillRecord | None:
        with self._lock:
            level = self._links.get((technician_id, skill_id))
            skill = self._skills.get(skill_id)
        if level is None or skill is None:
            return None
        return TechnicianSkillRecord(
            technician_id=technician_id,
            skill_id=skill_id,
            proficiency_level=level,
            skill_name=skill.skill_name,
            description=skill.description,
        )

    def assign_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
        proficiency_level: ProficiencyLevel,
    ) -> TechnicianSkillRecord:
        with self._lock:
            if (technician_id, skill_id) in self._links:
                raise ConflictError(
                    "This skill is already assigned to the technician.",
                    code="DUPLICATE_TECHNICIAN_SKILL",
                )
            skill = self._skills.get(skill_id)
            if skill is None:
                raise KeyError(f"Skill {skill_id} not found.")
            level = ProficiencyLevel(proficiency_level)
            self._links[(technician_id, skill_id)] = level
        return TechnicianSkillRecord(
            technician_id=technician_id,
            skill_id=skill_id,
            proficiency_level=level,
            skill_name=skill.skill_name,
            description=skill.description,
        )

    def update_technician_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
        proficiency_level: ProficiencyLevel,
    ) -> TechnicianSkillRecord | None:
        with self._lock:
            if (technician_id, skill_id) not in self._links:
                return None
            skill = self._skills.get(skill_id)
            if skill is None:
                return None
            level = ProficiencyLevel(proficiency_level)
            self._links[(technician_id, skill_id)] = level
        return TechnicianSkillRecord(
            technician_id=technician_id,
            skill_id=skill_id,
            proficiency_level=level,
            skill_name=skill.skill_name,
            description=skill.description,
        )

    def remove_technician_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
    ) -> bool:
        with self._lock:
            return self._links.pop((technician_id, skill_id), None) is not None

    def list_technician_skills(self, technician_id: uuid.UUID) -> list[TechnicianSkillRecord]:
        with self._lock:
            items = [
                TechnicianSkillRecord(
                    technician_id=tid,
                    skill_id=sid,
                    proficiency_level=level,
                    skill_name=self._skills[sid].skill_name,
                    description=self._skills[sid].description,
                )
                for (tid, sid), level in self._links.items()
                if tid == technician_id and sid in self._skills
            ]
        items.sort(key=lambda item: item.skill_name.lower())
        return items

    def list_technicians_by_skill(
        self,
        skill_id: uuid.UUID,
        *,
        active_only: bool = True,
    ) -> list[TechnicianRecord]:
        with self._lock:
            tech_ids = [tid for (tid, sid) in self._links if sid == skill_id]
        if self._technician_repo is None:
            return []
        results: list[TechnicianRecord] = []
        for tid in tech_ids:
            tech = self._technician_repo.get_by_id(tid)
            if tech is None:
                continue
            if active_only and tech.employment_status != EmploymentStatus.ACTIVE:
                continue
            results.append(tech)
        results.sort(key=lambda t: t.employee_code.lower())
        return results


def _skill_row_to_record(row: RowMapping) -> SkillRecord:
    return SkillRecord(
        skill_id=row["skill_id"],
        skill_name=row["skill_name"],
        description=row["description"],
    )


def _tech_skill_row_to_record(row: RowMapping) -> TechnicianSkillRecord:
    return TechnicianSkillRecord(
        technician_id=row["technician_id"],
        skill_id=row["skill_id"],
        proficiency_level=ProficiencyLevel(row["proficiency_level"]),
        skill_name=row["skill_name"],
        description=row["description"],
    )


def _tech_row_to_record(row: RowMapping) -> TechnicianRecord:
    return TechnicianRecord(
        technician_id=row["technician_id"],
        user_id=row["user_id"],
        employee_code=row["employee_code"],
        employment_status=EmploymentStatus(row["employment_status"]),
        joined_at=row["joined_at"],
        full_name=row["full_name"],
        username=row["username"],
        email=row["email"],
        phone=row["phone"],
        user_is_active=row["user_is_active"],
    )


class SqlAlchemySkillRepository:
    """PostgreSQL SQLAlchemy repository bound to approved `skill` & `technician_skill` tables."""

    _SORT_COLUMNS = {
        "skill_name": skill_table.c.skill_name,
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_by_id(self, skill_id: uuid.UUID) -> SkillRecord | None:
        stmt = select(skill_table).where(skill_table.c.skill_id == skill_id)
        row = self._db.execute(stmt).mappings().first()
        return _skill_row_to_record(row) if row is not None else None

    def get_by_name(self, skill_name: str) -> SkillRecord | None:
        key = _normalize_name(skill_name)
        if not key:
            return None
        stmt = select(skill_table).where(func.lower(skill_table.c.skill_name) == key)
        row = self._db.execute(stmt).mappings().first()
        return _skill_row_to_record(row) if row is not None else None

    def create(self, *, skill_name: str, description: str | None = None) -> SkillRecord:
        cleaned_name = skill_name.strip()
        cleaned_desc = description.strip() if description and description.strip() else None
        stmt = (
            insert(skill_table)
            .values(skill_name=cleaned_name, description=cleaned_desc)
            .returning(skill_table.c.skill_id)
        )
        try:
            skill_id = self._db.execute(stmt).scalar_one()
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            raise ConflictError(
                "A skill with this name already exists.",
                code="DUPLICATE_SKILL_NAME",
            ) from exc
        record = self.get_by_id(skill_id)
        assert record is not None
        return record

    def update(
        self,
        skill_id: uuid.UUID,
        *,
        update_skill_name: bool = False,
        skill_name: str | None = None,
        update_description: bool = False,
        description: str | None = None,
    ) -> SkillRecord | None:
        values: dict[str, object] = {}
        if update_skill_name and skill_name is not None:
            values["skill_name"] = skill_name.strip()
        if update_description:
            values["description"] = (
                description.strip() if description and description.strip() else None
            )
        if not values:
            return self.get_by_id(skill_id)

        stmt = (
            update(skill_table)
            .where(skill_table.c.skill_id == skill_id)
            .values(**values)
            .returning(skill_table.c.skill_id)
        )
        try:
            updated_id = self._db.execute(stmt).scalar_one_or_none()
            if updated_id is None:
                self._db.rollback()
                return None
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            raise ConflictError(
                "A skill with this name already exists.",
                code="DUPLICATE_SKILL_NAME",
            ) from exc
        return self.get_by_id(updated_id)

    def list_skills(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: SkillSortField = "skill_name",
        sort_order: SortDirection = "asc",
        search: str | None = None,
    ) -> tuple[list[SkillRecord], int]:
        filters = []
        if search:
            term = search.strip().lower()
            if term:
                pattern = f"%{term}%"
                filters.append(
                    or_(
                        func.lower(skill_table.c.skill_name).like(pattern),
                        func.lower(func.coalesce(skill_table.c.description, "")).like(pattern),
                    )
                )

        count_stmt = select(func.count(skill_table.c.skill_id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self._db.scalar(count_stmt) or 0)

        sort_col = self._SORT_COLUMNS[sort_by]
        order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()
        data_stmt = select(skill_table)
        if filters:
            data_stmt = data_stmt.where(*filters)
        data_stmt = (
            data_stmt.order_by(order_expr, skill_table.c.skill_id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = self._db.execute(data_stmt).mappings().all()
        return [_skill_row_to_record(row) for row in rows], total

    def get_technician_skill(
        self,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
    ) -> TechnicianSkillRecord | None:
        stmt = (
            select(
                technician_skill_table.c.technician_id,
                technician_skill_table.c.skill_id,
                technician_skill_table.c.proficiency_level,
                skill_table.c.skill_name,
                skill_table.c.description,
            )
            .join(skill_table, technician_skill_table.c.skill_id == skill_table.c.skill_id)
            .where(
                and_(
                    technician_skill_table.c.technician_id == technician_id,
                    technician_skill_table.c.skill_id == skill_id,
                )
            )
        )
        row = self._db.execute(stmt).mappings().first()
        return _tech_skill_row_to_record(row) if row is not None else None

    def assign_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
        proficiency_level: ProficiencyLevel,
    ) -> TechnicianSkillRecord:
        stmt = insert(technician_skill_table).values(
            technician_id=technician_id,
            skill_id=skill_id,
            proficiency_level=ProficiencyLevel(proficiency_level).value,
        )
        try:
            self._db.execute(stmt)
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            raise ConflictError(
                "This skill is already assigned to the technician.",
                code="DUPLICATE_TECHNICIAN_SKILL",
            ) from exc
        record = self.get_technician_skill(technician_id, skill_id)
        assert record is not None
        return record

    def update_technician_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
        proficiency_level: ProficiencyLevel,
    ) -> TechnicianSkillRecord | None:
        stmt = (
            update(technician_skill_table)
            .where(
                and_(
                    technician_skill_table.c.technician_id == technician_id,
                    technician_skill_table.c.skill_id == skill_id,
                )
            )
            .values(proficiency_level=ProficiencyLevel(proficiency_level).value)
            .returning(technician_skill_table.c.skill_id)
        )
        updated = self._db.execute(stmt).scalar_one_or_none()
        if updated is None:
            self._db.rollback()
            return None
        self._db.commit()
        return self.get_technician_skill(technician_id, skill_id)

    def remove_technician_skill(
        self,
        *,
        technician_id: uuid.UUID,
        skill_id: uuid.UUID,
    ) -> bool:
        stmt = delete(technician_skill_table).where(
            and_(
                technician_skill_table.c.technician_id == technician_id,
                technician_skill_table.c.skill_id == skill_id,
            )
        )
        result = self._db.execute(stmt)
        self._db.commit()
        return bool(result.rowcount)

    def list_technician_skills(self, technician_id: uuid.UUID) -> list[TechnicianSkillRecord]:
        stmt = (
            select(
                technician_skill_table.c.technician_id,
                technician_skill_table.c.skill_id,
                technician_skill_table.c.proficiency_level,
                skill_table.c.skill_name,
                skill_table.c.description,
            )
            .join(skill_table, technician_skill_table.c.skill_id == skill_table.c.skill_id)
            .where(technician_skill_table.c.technician_id == technician_id)
            .order_by(func.lower(skill_table.c.skill_name).asc())
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_tech_skill_row_to_record(row) for row in rows]

    def list_technicians_by_skill(
        self,
        skill_id: uuid.UUID,
        *,
        active_only: bool = True,
    ) -> list[TechnicianRecord]:
        stmt = (
            select(
                technician_table.c.technician_id,
                technician_table.c.user_id,
                technician_table.c.employee_code,
                technician_table.c.employment_status,
                technician_table.c.joined_at,
                AppUser.full_name.label("full_name"),
                AppUser.username.label("username"),
                AppUser.email.label("email"),
                AppUser.phone.label("phone"),
                AppUser.is_active.label("user_is_active"),
            )
            .select_from(
                technician_skill_table.join(
                    technician_table,
                    technician_skill_table.c.technician_id == technician_table.c.technician_id,
                ).join(AppUser, technician_table.c.user_id == AppUser.user_id)
            )
            .where(technician_skill_table.c.skill_id == skill_id)
        )
        if active_only:
            stmt = stmt.where(technician_table.c.employment_status == EmploymentStatus.ACTIVE.value)
        stmt = stmt.order_by(technician_table.c.employee_code.asc())
        rows = self._db.execute(stmt).mappings().all()
        return [_tech_row_to_record(row) for row in rows]
