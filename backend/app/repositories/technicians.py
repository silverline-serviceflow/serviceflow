"""Repository protocols and adapters for technician profile persistence (M5-01).

Maps directly to the approved `technician` table in `app.models.domain`
(`technician_id`, `user_id`, `employee_code`, `employment_status`, `joined_at`)
linked to `app_user` (`app.models.security.AppUser`). No schema or migration changes
are required for M5-01.
"""

from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from typing import Literal, Protocol

from sqlalchemy import RowMapping, func, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.models.domain import technician as technician_table
from app.models.security import AppUser
from app.repositories.staff_users import SortDirection, StaffUserRepository

TechnicianSortField = Literal["employee_code", "employment_status", "joined_at", "full_name"]

_AUTO_CODE_PREFIX = "TECH-"
_AUTO_CODE_RE = re.compile(r"^TECH-(\d+)$")


class EmploymentStatus(StrEnum):
    """Allowed values for `technician.employment_status` matching the DB CHECK constraint."""

    ACTIVE = "ACTIVE"
    INACTIVE = "INACTIVE"
    ON_LEAVE = "ON_LEAVE"


@dataclass(frozen=True, slots=True)
class TechnicianRecord:
    """Domain record mirroring `technician` joined with safe `app_user` display fields."""

    technician_id: uuid.UUID
    user_id: uuid.UUID
    employee_code: str
    employment_status: EmploymentStatus
    joined_at: date | None
    full_name: str | None = None
    username: str | None = None
    email: str | None = None
    phone: str | None = None
    user_is_active: bool | None = None


class TechnicianRepository(Protocol):
    """Persistence contract for technician profiles (M5-01)."""

    def get_by_id(self, technician_id: uuid.UUID) -> TechnicianRecord | None:
        """Fetch a technician profile by UUID."""

    def get_by_user_id(self, user_id: uuid.UUID) -> TechnicianRecord | None:
        """Fetch a technician profile by its linked `app_user.user_id`."""

    def get_by_employee_code(self, employee_code: str) -> TechnicianRecord | None:
        """Fetch a technician profile by case-insensitive `employee_code`."""

    def next_employee_code(self) -> str:
        """Return the next available auto-generated employee code (`TECH-XXXX`)."""

    def create(
        self,
        *,
        user_id: uuid.UUID,
        employee_code: str,
        employment_status: EmploymentStatus = EmploymentStatus.ACTIVE,
        joined_at: date | None = None,
    ) -> TechnicianRecord:
        """Persist a new technician profile enforcing unique `user_id` and `employee_code`."""

    def update(
        self,
        technician_id: uuid.UUID,
        *,
        update_employee_code: bool = False,
        employee_code: str | None = None,
        update_employment_status: bool = False,
        employment_status: EmploymentStatus | None = None,
        update_joined_at: bool = False,
        joined_at: date | None = None,
    ) -> TechnicianRecord | None:
        """Update selected fields on an existing technician profile."""

    def list_technicians(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: TechnicianSortField = "employee_code",
        sort_order: SortDirection = "asc",
        employment_status: EmploymentStatus | None = None,
        search: str | None = None,
    ) -> tuple[list[TechnicianRecord], int]:
        """Return a paginated, sorted, and filtered list of technician profiles and total count."""


def _normalize_employee_code(employee_code: str) -> str:
    return employee_code.strip().upper()


def _format_auto_code(seq_number: int) -> str:
    return f"{_AUTO_CODE_PREFIX}{seq_number:04d}"


def _next_sequence_from_codes(existing_codes: list[str]) -> int:
    highest = 0
    for code in existing_codes:
        match = _AUTO_CODE_RE.fullmatch(code.strip().upper())
        if match is not None:
            highest = max(highest, int(match.group(1)))
    return highest + 1


class InMemoryTechnicianRepository:
    """Thread-safe in-memory TechnicianRepository for isolated unit and API testing."""

    def __init__(self, user_repo: StaffUserRepository | None = None) -> None:
        self._lock = threading.Lock()
        self._user_repo = user_repo
        self._technicians: dict[uuid.UUID, TechnicianRecord] = {}
        self._by_user_id: dict[uuid.UUID, uuid.UUID] = {}
        self._by_employee_code: dict[str, uuid.UUID] = {}

    def _enrich_with_user(self, record: TechnicianRecord) -> TechnicianRecord:
        if self._user_repo is None:
            return record
        user = self._user_repo.get_by_id(record.user_id)
        if user is None:
            return record
        return replace(
            record,
            full_name=user.full_name,
            username=user.username,
            email=user.email,
            phone=user.phone,
            user_is_active=user.is_active,
        )

    def get_by_id(self, technician_id: uuid.UUID) -> TechnicianRecord | None:
        with self._lock:
            record = self._technicians.get(technician_id)
        return self._enrich_with_user(record) if record is not None else None

    def get_by_user_id(self, user_id: uuid.UUID) -> TechnicianRecord | None:
        with self._lock:
            tech_id = self._by_user_id.get(user_id)
            record = self._technicians.get(tech_id) if tech_id is not None else None
        return self._enrich_with_user(record) if record is not None else None

    def get_by_employee_code(self, employee_code: str) -> TechnicianRecord | None:
        normalized = _normalize_employee_code(employee_code)
        if not normalized:
            return None
        with self._lock:
            tech_id = self._by_employee_code.get(normalized)
            record = self._technicians.get(tech_id) if tech_id is not None else None
        return self._enrich_with_user(record) if record is not None else None

    def next_employee_code(self) -> str:
        with self._lock:
            seq = _next_sequence_from_codes(list(self._by_employee_code.keys()))
            candidate = _format_auto_code(seq)
            while candidate in self._by_employee_code:
                seq += 1
                candidate = _format_auto_code(seq)
            return candidate

    def create(
        self,
        *,
        user_id: uuid.UUID,
        employee_code: str,
        employment_status: EmploymentStatus = EmploymentStatus.ACTIVE,
        joined_at: date | None = None,
    ) -> TechnicianRecord:
        normalized_code = _normalize_employee_code(employee_code)
        with self._lock:
            if user_id in self._by_user_id:
                raise ConflictError(
                    "A technician profile already exists for this staff user.",
                    code="DUPLICATE_TECHNICIAN_PROFILE",
                )
            if normalized_code in self._by_employee_code:
                raise ConflictError(
                    "A technician with this employee code already exists.",
                    code="DUPLICATE_EMPLOYEE_CODE",
                )

            tech_id = uuid.uuid4()
            record = TechnicianRecord(
                technician_id=tech_id,
                user_id=user_id,
                employee_code=normalized_code,
                employment_status=EmploymentStatus(employment_status),
                joined_at=joined_at,
            )
            self._technicians[tech_id] = record
            self._by_user_id[user_id] = tech_id
            self._by_employee_code[normalized_code] = tech_id
        return self._enrich_with_user(record)

    def update(
        self,
        technician_id: uuid.UUID,
        *,
        update_employee_code: bool = False,
        employee_code: str | None = None,
        update_employment_status: bool = False,
        employment_status: EmploymentStatus | None = None,
        update_joined_at: bool = False,
        joined_at: date | None = None,
    ) -> TechnicianRecord | None:
        with self._lock:
            existing = self._technicians.get(technician_id)
            if existing is None:
                return None

            new_code = existing.employee_code
            if update_employee_code and employee_code is not None:
                normalized_code = _normalize_employee_code(employee_code)
                owner_id = self._by_employee_code.get(normalized_code)
                if owner_id is not None and owner_id != technician_id:
                    raise ConflictError(
                        "A technician with this employee code already exists.",
                        code="DUPLICATE_EMPLOYEE_CODE",
                    )
                new_code = normalized_code

            new_status = existing.employment_status
            if update_employment_status and employment_status is not None:
                new_status = EmploymentStatus(employment_status)

            new_joined_at = joined_at if update_joined_at else existing.joined_at

            if new_code != existing.employee_code:
                self._by_employee_code.pop(existing.employee_code, None)
                self._by_employee_code[new_code] = technician_id

            updated = replace(
                existing,
                employee_code=new_code,
                employment_status=new_status,
                joined_at=new_joined_at,
            )
            self._technicians[technician_id] = updated
        return self._enrich_with_user(updated)

    def list_technicians(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: TechnicianSortField = "employee_code",
        sort_order: SortDirection = "asc",
        employment_status: EmploymentStatus | None = None,
        search: str | None = None,
    ) -> tuple[list[TechnicianRecord], int]:
        with self._lock:
            raw_records = list(self._technicians.values())

        records = [self._enrich_with_user(r) for r in raw_records]
        if employment_status is not None:
            records = [r for r in records if r.employment_status == employment_status]
        if search:
            term = search.strip().lower()
            if term:
                records = [
                    r
                    for r in records
                    if term in r.employee_code.lower()
                    or (r.full_name is not None and term in r.full_name.lower())
                    or (r.username is not None and term in r.username.lower())
                    or (r.email is not None and term in r.email.lower())
                ]

        reverse = sort_order == "desc"

        def sort_key(record: TechnicianRecord) -> tuple[int, object]:
            value = getattr(record, sort_by)
            if value is None:
                return (1, "")
            if isinstance(value, EmploymentStatus):
                return (0, value.value)
            if isinstance(value, str):
                return (0, value.lower())
            return (0, value)

        records.sort(key=sort_key, reverse=reverse)
        total = len(records)
        offset = (page - 1) * page_size
        return records[offset : offset + page_size], total


def _row_to_record(row: RowMapping) -> TechnicianRecord:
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


class SqlAlchemyTechnicianRepository:
    """PostgreSQL SQLAlchemy repository bound to the approved `technician` baseline table."""

    _SORT_COLUMNS = {
        "employee_code": technician_table.c.employee_code,
        "employment_status": technician_table.c.employment_status,
        "joined_at": technician_table.c.joined_at,
        "full_name": AppUser.full_name,
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    def _base_select(self):
        return select(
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
        ).join(AppUser, technician_table.c.user_id == AppUser.user_id)

    def _raise_conflict_from_integrity_error(self, exc: IntegrityError) -> None:
        detail = str(exc.orig or exc).lower()
        if "user_id" in detail:
            raise ConflictError(
                "A technician profile already exists for this staff user.",
                code="DUPLICATE_TECHNICIAN_PROFILE",
            ) from exc
        if "employee_code" in detail:
            raise ConflictError(
                "A technician with this employee code already exists.",
                code="DUPLICATE_EMPLOYEE_CODE",
            ) from exc
        raise ConflictError(
            "Technician profile conflicts with an existing record.",
            code="TECHNICIAN_CONFLICT",
        ) from exc

    def get_by_id(self, technician_id: uuid.UUID) -> TechnicianRecord | None:
        stmt = self._base_select().where(technician_table.c.technician_id == technician_id)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def get_by_user_id(self, user_id: uuid.UUID) -> TechnicianRecord | None:
        stmt = self._base_select().where(technician_table.c.user_id == user_id)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def get_by_employee_code(self, employee_code: str) -> TechnicianRecord | None:
        normalized = _normalize_employee_code(employee_code)
        if not normalized:
            return None
        stmt = self._base_select().where(func.upper(technician_table.c.employee_code) == normalized)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def next_employee_code(self) -> str:
        stmt = select(technician_table.c.employee_code).where(
            technician_table.c.employee_code.like(f"{_AUTO_CODE_PREFIX}%")
        )
        existing_codes = list(self._db.scalars(stmt).all())
        seq = _next_sequence_from_codes(existing_codes)
        return _format_auto_code(seq)

    def create(
        self,
        *,
        user_id: uuid.UUID,
        employee_code: str,
        employment_status: EmploymentStatus = EmploymentStatus.ACTIVE,
        joined_at: date | None = None,
    ) -> TechnicianRecord:
        normalized_code = _normalize_employee_code(employee_code)
        stmt = (
            insert(technician_table)
            .values(
                user_id=user_id,
                employee_code=normalized_code,
                employment_status=EmploymentStatus(employment_status).value,
                joined_at=joined_at,
            )
            .returning(technician_table.c.technician_id)
        )
        try:
            tech_id = self._db.execute(stmt).scalar_one()
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            self._raise_conflict_from_integrity_error(exc)
            raise AssertionError("unreachable") from exc
        record = self.get_by_id(tech_id)
        assert record is not None
        return record

    def update(
        self,
        technician_id: uuid.UUID,
        *,
        update_employee_code: bool = False,
        employee_code: str | None = None,
        update_employment_status: bool = False,
        employment_status: EmploymentStatus | None = None,
        update_joined_at: bool = False,
        joined_at: date | None = None,
    ) -> TechnicianRecord | None:
        values: dict[str, object] = {}
        if update_employee_code and employee_code is not None:
            values["employee_code"] = _normalize_employee_code(employee_code)
        if update_employment_status and employment_status is not None:
            values["employment_status"] = EmploymentStatus(employment_status).value
        if update_joined_at:
            values["joined_at"] = joined_at

        if not values:
            return self.get_by_id(technician_id)

        stmt = (
            update(technician_table)
            .where(technician_table.c.technician_id == technician_id)
            .values(**values)
            .returning(technician_table.c.technician_id)
        )
        try:
            updated_id = self._db.execute(stmt).scalar_one_or_none()
            if updated_id is None:
                self._db.rollback()
                return None
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            self._raise_conflict_from_integrity_error(exc)
            raise AssertionError("unreachable") from exc
        return self.get_by_id(updated_id)

    def list_technicians(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: TechnicianSortField = "employee_code",
        sort_order: SortDirection = "asc",
        employment_status: EmploymentStatus | None = None,
        search: str | None = None,
    ) -> tuple[list[TechnicianRecord], int]:
        filters = []
        if employment_status is not None:
            filters.append(technician_table.c.employment_status == employment_status.value)
        if search:
            term = search.strip().lower()
            if term:
                pattern = f"%{term}%"
                filters.append(
                    or_(
                        func.lower(technician_table.c.employee_code).like(pattern),
                        func.lower(AppUser.full_name).like(pattern),
                        func.lower(AppUser.username).like(pattern),
                        func.lower(AppUser.email).like(pattern),
                    )
                )

        count_stmt = select(func.count(technician_table.c.technician_id)).select_from(
            technician_table.join(AppUser, technician_table.c.user_id == AppUser.user_id)
        )
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self._db.scalar(count_stmt) or 0)

        sort_col = self._SORT_COLUMNS[sort_by]
        order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()
        data_stmt = self._base_select()
        if filters:
            data_stmt = data_stmt.where(*filters)
        data_stmt = (
            data_stmt.order_by(order_expr, technician_table.c.technician_id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = self._db.execute(data_stmt).mappings().all()
        return [_row_to_record(row) for row in rows], total
