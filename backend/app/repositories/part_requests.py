"""SQLAlchemy Core repository for M6-03 parts requests and request line items."""

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, desc, func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.models.domain import (
    part,
    part_request,
    part_request_item,
    service_job,
    technician,
    technician_assignment,
)
from app.schemas.part_requests import PartRequestItemStatus, PartRequestStatus

_QTY_QUANTUM = Decimal("0.001")
ELIGIBLE_JOB_STATUSES: frozenset[str] = frozenset({"ASSIGNED", "IN_PROGRESS", "ON_HOLD"})


def _quantize_qty(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(_QTY_QUANTUM)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _extract_integrity_details(exc: IntegrityError) -> tuple[str | None, str]:
    constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
    error_message = str(exc.orig) if exc.orig is not None else ""
    return constraint_name, error_message


@dataclass(frozen=True, slots=True)
class TechnicianProfileRecord:
    """Read-only projection of a staff user's technician profile."""

    technician_id: uuid.UUID
    user_id: uuid.UUID
    employee_code: str
    employment_status: str


@dataclass(frozen=True, slots=True)
class PartRequestItemDraft:
    """Validated item line draft passed from service to repository for atomic creation."""

    part_id: uuid.UUID
    requested_quantity: Decimal
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class PartRequestItemRecord:
    """Read-only representation of a persisted part_request_item joined with part details."""

    request_item_id: uuid.UUID
    part_request_id: uuid.UUID
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    requested_quantity: Decimal
    approved_quantity: Decimal
    item_status: PartRequestItemStatus
    notes: str | None


@dataclass(frozen=True, slots=True)
class PartRequestRecord:
    """Read-only representation of a persisted part_request header with job info and items."""

    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    job_type: str
    job_status: str
    requested_by_technician_id: uuid.UUID
    request_status: PartRequestStatus
    requested_at: datetime
    reviewed_by_user_id: uuid.UUID | None
    reviewed_at: datetime | None
    review_note: str | None
    items: tuple[PartRequestItemRecord, ...]


def _to_item_record(row: Mapping[str, Any]) -> PartRequestItemRecord:
    return PartRequestItemRecord(
        request_item_id=row["request_item_id"],
        part_request_id=row["part_request_id"],
        part_id=row["part_id"],
        sku=row["sku"],
        part_name=row["part_name"],
        unit_of_measure=row["unit_of_measure"],
        requested_quantity=_quantize_qty(row["requested_quantity"]),
        approved_quantity=_quantize_qty(row["approved_quantity"]),
        item_status=PartRequestItemStatus(row["item_status"]),
        notes=row["notes"],
    )


def _to_request_record(
    row: Mapping[str, Any],
    items: Sequence[PartRequestItemRecord],
) -> PartRequestRecord:
    requested_at = _ensure_utc(row["requested_at"])
    assert requested_at is not None
    return PartRequestRecord(
        part_request_id=row["part_request_id"],
        job_id=row["job_id"],
        job_number=row["job_number"],
        job_type=row["job_type"],
        job_status=row["job_status"],
        requested_by_technician_id=row["requested_by_technician_id"],
        request_status=PartRequestStatus(row["request_status"]),
        requested_at=requested_at,
        reviewed_by_user_id=row["reviewed_by_user_id"],
        reviewed_at=_ensure_utc(row["reviewed_at"]),
        review_note=row["review_note"],
        items=tuple(items),
    )


class SqlAlchemyPartRequestRepository:
    """Transaction-safe SQLAlchemy repository for M6-03 technician parts requests."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _is_postgresql(self) -> bool:
        bind = self._db.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_technician_by_user_id(self, user_id: uuid.UUID) -> TechnicianProfileRecord | None:
        """Resolve the technician profile linked to an authenticated staff user."""
        stmt = select(
            technician.c.technician_id,
            technician.c.user_id,
            technician.c.employee_code,
            technician.c.employment_status,
        ).where(technician.c.user_id == user_id)
        row = self._db.execute(stmt).mappings().one_or_none()
        if row is None:
            return None
        return TechnicianProfileRecord(
            technician_id=row["technician_id"],
            user_id=row["user_id"],
            employee_code=row["employee_code"],
            employment_status=row["employment_status"],
        )

    def _load_items_for_requests(
        self,
        request_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, list[PartRequestItemRecord]]:
        if not request_ids:
            return {}
        stmt = (
            select(
                part_request_item.c.request_item_id,
                part_request_item.c.part_request_id,
                part_request_item.c.part_id,
                part.c.sku,
                part.c.part_name,
                part.c.unit_of_measure,
                part_request_item.c.requested_quantity,
                part_request_item.c.approved_quantity,
                part_request_item.c.item_status,
                part_request_item.c.notes,
            )
            .select_from(
                part_request_item.join(part, part.c.part_id == part_request_item.c.part_id)
            )
            .where(part_request_item.c.part_request_id.in_(request_ids))
            .order_by(
                part_request_item.c.part_request_id.asc(),
                part.c.sku.asc(),
                part_request_item.c.request_item_id.asc(),
            )
        )
        rows = self._db.execute(stmt).mappings().all()
        grouped: dict[uuid.UUID, list[PartRequestItemRecord]] = {rid: [] for rid in request_ids}
        for row in rows:
            item_record = _to_item_record(row)
            grouped[item_record.part_request_id].append(item_record)
        return grouped

    def _request_header_select(self) -> Any:
        return select(
            part_request.c.part_request_id,
            part_request.c.job_id,
            service_job.c.job_number,
            service_job.c.job_type,
            service_job.c.current_status.label("job_status"),
            part_request.c.requested_by_technician_id,
            part_request.c.request_status,
            part_request.c.requested_at,
            part_request.c.reviewed_by_user_id,
            part_request.c.reviewed_at,
            part_request.c.review_note,
        ).select_from(part_request.join(service_job, service_job.c.job_id == part_request.c.job_id))

    def create(
        self,
        *,
        technician_user_id: uuid.UUID,
        job_id: uuid.UUID,
        items: Sequence[PartRequestItemDraft],
        audit_callback: Callable[[PartRequestRecord], None] | None = None,
    ) -> PartRequestRecord:
        """Atomically validate job/assignment/parts and persist header + items + audit log.

        Lock order (PostgreSQL):
        ``technician (FOR SHARE)`` -> ``service_job (FOR SHARE)`` ->
        ``technician_assignment (FOR SHARE)`` -> ``part (FOR SHARE, ordered by part_id)``.
        Does not read or mutate ``stock_balance`` or ``stock_movement``.
        """
        if not items:
            raise BusinessRuleError(
                "A parts request must contain at least one item.",
                code="EMPTY_PART_REQUEST_ITEMS",
            )

        is_pg = self._is_postgresql()
        try:
            # 1. Lock and validate technician profile for the authenticated user
            tech_stmt = select(
                technician.c.technician_id,
                technician.c.user_id,
                technician.c.employee_code,
                technician.c.employment_status,
            ).where(technician.c.user_id == technician_user_id)
            if is_pg:
                tech_stmt = tech_stmt.with_for_update(read=True)
            tech_row = self._db.execute(tech_stmt).mappings().one_or_none()
            if tech_row is None:
                raise ForbiddenError(
                    "An active technician profile is required to submit parts requests.",
                    code="TECHNICIAN_PROFILE_REQUIRED",
                )
            if tech_row["employment_status"] != "ACTIVE":
                raise ForbiddenError(
                    "Only active technicians can submit parts requests.",
                    code="TECHNICIAN_NOT_ACTIVE",
                )
            technician_id: uuid.UUID = tech_row["technician_id"]

            # 2. Lock and validate service job existence
            job_stmt = select(
                service_job.c.job_id,
                service_job.c.job_number,
                service_job.c.job_type,
                service_job.c.current_status,
            ).where(service_job.c.job_id == job_id)
            if is_pg:
                job_stmt = job_stmt.with_for_update(read=True)
            job_row = self._db.execute(job_stmt).mappings().one_or_none()
            if job_row is None:
                raise NotFoundError(
                    "Service job not found.",
                    code="SERVICE_JOB_NOT_FOUND",
                )

            # 3. Validate active technician assignment BEFORE checking job status
            # so unassigned technicians cannot probe job status.
            assignment_stmt = select(technician_assignment.c.assignment_id).where(
                and_(
                    technician_assignment.c.job_id == job_id,
                    technician_assignment.c.technician_id == technician_id,
                    technician_assignment.c.assignment_status == "ACTIVE",
                )
            )
            if is_pg:
                assignment_stmt = assignment_stmt.with_for_update(read=True)
            assignment_row = self._db.execute(assignment_stmt).first()
            if assignment_row is None:
                raise ForbiddenError(
                    "You can only submit parts requests for service jobs actively assigned to you.",
                    code="JOB_NOT_ASSIGNED_TO_TECHNICIAN",
                )

            # 4. Validate job eligibility status
            job_status: str = job_row["current_status"]
            if job_status not in ELIGIBLE_JOB_STATUSES:
                raise BusinessRuleError(
                    f"Service job in status '{job_status}' is not eligible for parts requests.",
                    code="JOB_NOT_ELIGIBLE_FOR_PART_REQUEST",
                )

            # 5. Lock and validate all requested catalogue parts in deterministic part_id order
            unique_part_ids = sorted({item.part_id for item in items})
            if len(unique_part_ids) != len(items):
                raise BusinessRuleError(
                    "Duplicate part_id entries are not allowed within the same parts request.",
                    code="DUPLICATE_PART_IN_REQUEST",
                )

            parts_stmt = (
                select(
                    part.c.part_id,
                    part.c.sku,
                    part.c.part_name,
                    part.c.unit_of_measure,
                    part.c.is_active,
                )
                .where(part.c.part_id.in_(unique_part_ids))
                .order_by(part.c.part_id.asc())
            )
            if is_pg:
                parts_stmt = parts_stmt.with_for_update(read=True)
            part_rows = self._db.execute(parts_stmt).mappings().all()
            parts_by_id = {row["part_id"]: row for row in part_rows}

            for item in items:
                part_row = parts_by_id.get(item.part_id)
                if part_row is None:
                    raise NotFoundError(
                        "One or more requested parts were not found in the catalogue.",
                        code="PART_NOT_FOUND",
                    )
                if not part_row["is_active"]:
                    raise BusinessRuleError(
                        f"Inactive part '{part_row['sku']}' cannot be requested.",
                        code="INACTIVE_PART",
                    )

            # 6. Insert part_request header (always PENDING, unreviewed)
            now_utc = datetime.now(UTC)
            request_id = uuid.uuid4()
            header_row = (
                self._db.execute(
                    insert(part_request)
                    .values(
                        part_request_id=request_id,
                        job_id=job_id,
                        requested_by_technician_id=technician_id,
                        reviewed_by_user_id=None,
                        request_status=PartRequestStatus.PENDING.value,
                        requested_at=now_utc,
                        reviewed_at=None,
                        review_note=None,
                    )
                    .returning(part_request)
                )
                .mappings()
                .one()
            )

            # 7. Insert all part_request_item lines atomically
            created_items: list[PartRequestItemRecord] = []
            for item in items:
                item_id = uuid.uuid4()
                qty = _quantize_qty(item.requested_quantity)
                item_row = (
                    self._db.execute(
                        insert(part_request_item)
                        .values(
                            request_item_id=item_id,
                            part_request_id=request_id,
                            part_id=item.part_id,
                            requested_quantity=qty,
                            approved_quantity=Decimal("0.000"),
                            item_status=PartRequestItemStatus.PENDING.value,
                            notes=item.notes,
                        )
                        .returning(part_request_item)
                    )
                    .mappings()
                    .one()
                )
                part_row = parts_by_id[item.part_id]
                created_items.append(
                    PartRequestItemRecord(
                        request_item_id=item_row["request_item_id"],
                        part_request_id=item_row["part_request_id"],
                        part_id=item_row["part_id"],
                        sku=part_row["sku"],
                        part_name=part_row["part_name"],
                        unit_of_measure=part_row["unit_of_measure"],
                        requested_quantity=_quantize_qty(item_row["requested_quantity"]),
                        approved_quantity=_quantize_qty(item_row["approved_quantity"]),
                        item_status=PartRequestItemStatus(item_row["item_status"]),
                        notes=item_row["notes"],
                    )
                )

            created_items.sort(key=lambda entry: (entry.sku, entry.request_item_id))
            requested_at = _ensure_utc(header_row["requested_at"])
            assert requested_at is not None
            created_record = PartRequestRecord(
                part_request_id=header_row["part_request_id"],
                job_id=header_row["job_id"],
                job_number=job_row["job_number"],
                job_type=job_row["job_type"],
                job_status=job_status,
                requested_by_technician_id=header_row["requested_by_technician_id"],
                request_status=PartRequestStatus(header_row["request_status"]),
                requested_at=requested_at,
                reviewed_by_user_id=header_row["reviewed_by_user_id"],
                reviewed_at=_ensure_utc(header_row["reviewed_at"]),
                review_note=header_row["review_note"],
                items=tuple(created_items),
            )

            # 8. Write audit log inside the same transaction
            if audit_callback is not None:
                audit_callback(created_record)

            self._db.commit()
            return created_record
        except IntegrityError as exc:
            self._db.rollback()
            constraint_name, error_message = _extract_integrity_details(exc)
            lowered = f"{constraint_name or ''} {error_message}".lower()
            if "uq_part_request_item" in lowered or "unique" in lowered:
                raise ConflictError(
                    "Duplicate part entry within the same parts request.",
                    code="DUPLICATE_PART_IN_REQUEST",
                ) from exc
            if "requested_quantity" in lowered or "check" in lowered:
                raise BusinessRuleError(
                    "Requested quantity must be greater than zero.",
                    code="INVALID_REQUESTED_QUANTITY",
                ) from exc
            raise ConflictError(
                "Parts request could not be saved due to a data integrity constraint.",
                code="PART_REQUEST_INTEGRITY_ERROR",
            ) from exc
        except Exception:
            self._db.rollback()
            raise

    def list_for_technician(
        self,
        *,
        technician_id: uuid.UUID,
        job_id: uuid.UUID | None = None,
        request_status: PartRequestStatus | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartRequestRecord], int]:
        """Return paginated parts requests owned strictly by the given technician."""
        conditions = [part_request.c.requested_by_technician_id == technician_id]
        if job_id is not None:
            conditions.append(part_request.c.job_id == job_id)
        if request_status is not None:
            conditions.append(part_request.c.request_status == request_status.value)

        where_clause = and_(*conditions)
        total_stmt = select(func.count()).select_from(part_request).where(where_clause)
        total = int(self._db.execute(total_stmt).scalar_one())
        if total == 0:
            return [], 0

        offset = (page - 1) * page_size
        headers_stmt = (
            self._request_header_select()
            .where(where_clause)
            .order_by(
                desc(part_request.c.requested_at),
                desc(part_request.c.part_request_id),
            )
            .offset(offset)
            .limit(page_size)
        )
        header_rows = self._db.execute(headers_stmt).mappings().all()
        request_ids = [row["part_request_id"] for row in header_rows]
        items_by_request = self._load_items_for_requests(request_ids)

        records = [
            _to_request_record(row, items_by_request.get(row["part_request_id"], ()))
            for row in header_rows
        ]
        return records, total

    def get_for_technician(
        self,
        *,
        part_request_id: uuid.UUID,
        technician_id: uuid.UUID,
    ) -> PartRequestRecord | None:
        """Fetch a single parts request strictly scoped to the owning technician."""
        stmt = self._request_header_select().where(
            and_(
                part_request.c.part_request_id == part_request_id,
                part_request.c.requested_by_technician_id == technician_id,
            )
        )
        header_row = self._db.execute(stmt).mappings().one_or_none()
        if header_row is None:
            return None
        items_by_request = self._load_items_for_requests([part_request_id])
        return _to_request_record(header_row, items_by_request.get(part_request_id, ()))
