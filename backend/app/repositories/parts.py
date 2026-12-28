"""SQLAlchemy Core repository for the parts catalogue."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.domain import part


@dataclass(frozen=True)
class PartRecord:
    """Read-only representation of a catalogue part."""

    part_id: uuid.UUID
    sku: str
    part_name: str
    description: str | None
    unit_of_measure: str
    reorder_level: Decimal
    is_active: bool
    created_at: datetime


def _to_record(row: Mapping[str, Any]) -> PartRecord:
    """Convert a database row into a PartRecord."""
    return PartRecord(
        part_id=row["part_id"],
        sku=row["sku"],
        part_name=row["part_name"],
        description=row["description"],
        unit_of_measure=row["unit_of_measure"],
        reorder_level=row["reorder_level"],
        is_active=row["is_active"],
        created_at=row["created_at"],
    )


class SqlAlchemyPartRepository:
    """PostgreSQL repository for the part catalogue."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def create(
        self,
        *,
        sku: str,
        part_name: str,
        unit_of_measure: str,
        reorder_level: Decimal,
        description: str | None = None,
    ) -> PartRecord:
        values = {
            "sku": sku.strip().upper(),
            "part_name": part_name.strip(),
            "description": description.strip() if description else None,
            "unit_of_measure": unit_of_measure.strip().upper(),
            "reorder_level": reorder_level,
        }
        try:
            result = self._db.execute(insert(part).values(**values).returning(part))
            row = result.mappings().one()
            self._db.commit()
            return _to_record(row)
        except IntegrityError as exc:
            constraint_name = getattr(
                getattr(exc.orig, "diag", None),
                "constraint_name",
                None,
            )
            error_message = str(exc.orig)

            self._db.rollback()

            if constraint_name == "uq_part_sku" or (
                "UNIQUE constraint failed: part.sku" in error_message
            ):
                raise ConflictError(
                    "A part with this SKU already exists.",
                    code="DUPLICATE_PART_SKU",
                ) from exc

            raise

    def get_by_id(self, part_id: uuid.UUID) -> PartRecord | None:
        stmt = select(part).where(part.c.part_id == part_id)
        row = self._db.execute(stmt).mappings().one_or_none()

        return _to_record(row) if row is not None else None

    def get_by_sku(self, sku: str) -> PartRecord | None:
        stmt = select(part).where(part.c.sku == sku.strip().upper())
        row = self._db.execute(stmt).mappings().one_or_none()

        return _to_record(row) if row is not None else None

    def update(
        self,
        part_id: uuid.UUID,
        values: dict[str, Any],
    ) -> PartRecord:
        allowed_fields = {
            "sku",
            "part_name",
            "description",
            "unit_of_measure",
            "reorder_level",
            "is_active",
        }

        if not values or not set(values).issubset(allowed_fields):
            raise BusinessRuleError(
                "Invalid or empty part update.",
                code="INVALID_PART_UPDATE",
            )

        cleaned = dict(values)

        if "sku" in cleaned:
            cleaned["sku"] = cleaned["sku"].strip().upper()

        if "part_name" in cleaned:
            cleaned["part_name"] = cleaned["part_name"].strip()

        if "unit_of_measure" in cleaned:
            cleaned["unit_of_measure"] = cleaned["unit_of_measure"].strip().upper()

        if "description" in cleaned and cleaned["description"] is not None:
            cleaned["description"] = cleaned["description"].strip() or None

        try:
            stmt = update(part).where(part.c.part_id == part_id).values(**cleaned).returning(part)

            row = self._db.execute(stmt).mappings().one_or_none()

            if row is None:
                self._db.rollback()
                raise NotFoundError(
                    "Part does not exist.",
                    code="PART_NOT_FOUND",
                )

            self._db.commit()
            return _to_record(row)

        except IntegrityError as exc:
            constraint_name = getattr(
                getattr(exc.orig, "diag", None),
                "constraint_name",
                None,
            )
            error_message = str(exc.orig)

            self._db.rollback()

            if constraint_name == "uq_part_sku" or (
                "UNIQUE constraint failed: part.sku" in error_message
            ):
                raise ConflictError(
                    "A part with this SKU already exists.",
                    code="DUPLICATE_PART_SKU",
                ) from exc

            raise

    def list_parts(
        self,
        *,
        search: str | None = None,
        is_active: bool | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[PartRecord]:
        stmt = select(part)

        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(part.c.sku.ilike(term) | part.c.part_name.ilike(term))

        if is_active is not None:
            stmt = stmt.where(part.c.is_active == is_active)

        stmt = stmt.order_by(part.c.part_name.asc()).limit(limit).offset(offset)

        rows = self._db.execute(stmt).mappings().all()

        return [_to_record(row) for row in rows]

    def count_parts(
        self,
        *,
        search: str | None = None,
        is_active: bool | None = None,
    ) -> int:
        """Return the total number of parts matching the supplied filters."""
        stmt = select(func.count()).select_from(part)

        if search:
            term = f"%{search.strip()}%"
            stmt = stmt.where(part.c.sku.ilike(term) | part.c.part_name.ilike(term))

        if is_active is not None:
            stmt = stmt.where(part.c.is_active == is_active)

        return self._db.execute(stmt).scalar_one()
