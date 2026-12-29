"""SQLAlchemy Core repository for M6-05 transactional parts issuing from common SHOP stock."""

import threading
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, and_, cast, desc, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.models.domain import (
    part,
    part_issue,
    part_issue_item,
    part_request,
    part_request_item,
    service_job,
    stock_balance,
    stock_location,
    stock_movement,
    technician,
)
from app.models.security import AppUser
from app.models.service_job import JobStatus
from app.schemas.part_requests import PartRequestItemStatus, PartRequestStatus
from app.schemas.stock import StockLocationType, StockMovementType

_QTY_QUANTUM = Decimal("0.001")
_ISSUABLE_REQUEST_STATUSES: frozenset[str] = frozenset(
    {PartRequestStatus.APPROVED.value, PartRequestStatus.PARTIALLY_APPROVED.value}
)
_ISSUABLE_ITEM_STATUSES: frozenset[str] = frozenset(
    {PartRequestItemStatus.APPROVED.value, PartRequestItemStatus.PARTIALLY_APPROVED.value}
)
ELIGIBLE_ISSUE_JOB_STATUSES: frozenset[str] = frozenset(
    {
        JobStatus.ASSIGNED.value,
        JobStatus.IN_PROGRESS.value,
        JobStatus.ON_HOLD.value,
    }
)
_SQLITE_LOCK_REGISTRY_GUARD = threading.Lock()
_SQLITE_ISSUE_LOCKS: dict[str, threading.Lock] = {}


def _get_sqlite_lock(lock_key: str) -> threading.Lock:
    with _SQLITE_LOCK_REGISTRY_GUARD:
        lock = _SQLITE_ISSUE_LOCKS.get(lock_key)
        if lock is None:
            lock = threading.Lock()
            _SQLITE_ISSUE_LOCKS[lock_key] = lock
        return lock


@contextmanager
def _issue_advisory_lock(db: Session, lock_key: str) -> Iterator[None]:
    """Serialize critical sections via 64-bit PG advisory xact lock (or local lock on SQLite)."""
    bind = db.get_bind()
    dialect_name = bind.dialect.name if bind is not None else None
    if dialect_name == "postgresql":
        db.execute(
            select(func.pg_advisory_xact_lock(func.hashtextextended(lock_key, cast(0, BigInteger))))
        )
        yield
        return

    if dialect_name == "sqlite":
        lock = _get_sqlite_lock(lock_key)
        with lock:
            yield
        return

    yield


def _quantize_qty(value: Decimal | int | str) -> Decimal:
    return Decimal(value).quantize(_QTY_QUANTUM)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _extract_integrity_details(exc: IntegrityError) -> tuple[str | None, str]:
    constraint_name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
    error_message = str(exc.orig) if exc.orig is not None else ""
    return constraint_name, error_message


@dataclass(frozen=True, slots=True)
class PartIssueItemDraft:
    """Validated issue line draft passed from service to repository."""

    request_item_id: uuid.UUID
    issued_quantity: Decimal


@dataclass(frozen=True, slots=True)
class PartIssueItemRecord:
    """Read-only representation of a persisted part_issue_item line."""

    issue_item_id: uuid.UUID
    part_issue_id: uuid.UUID
    request_item_id: uuid.UUID
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    requested_quantity: Decimal
    approved_quantity: Decimal
    issued_quantity: Decimal
    total_issued_quantity: Decimal
    remaining_approved_quantity: Decimal
    movement_id: uuid.UUID | None
    shop_balance_after: Decimal | None


@dataclass(frozen=True, slots=True)
class PartIssueRecord:
    """Read-only representation of a persisted part_issue header with items."""

    part_issue_id: uuid.UUID
    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    issued_to_technician_id: uuid.UUID
    issued_to_technician_employee_code: str
    issued_to_technician_name: str
    source_location_id: uuid.UUID
    source_location_name: str
    destination_location_id: uuid.UUID | None
    issued_by_user_id: uuid.UUID
    issued_at: datetime
    notes: str | None
    items: tuple[PartIssueItemRecord, ...]


@dataclass(frozen=True, slots=True)
class PartRequestIssuanceItemSummaryRecord:
    """Read-only summary of approved vs issued vs remaining quantity for one request item."""

    request_item_id: uuid.UUID
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    item_status: PartRequestItemStatus
    requested_quantity: Decimal
    approved_quantity: Decimal
    total_issued_quantity: Decimal
    remaining_approved_quantity: Decimal


@dataclass(frozen=True, slots=True)
class PartRequestIssuanceSummaryRecord:
    """Read-only summary of a part request's issuance eligibility and batch progress."""

    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    requested_by_technician_id: uuid.UUID
    requested_by_technician_employee_code: str
    requested_by_technician_name: str
    request_status: PartRequestStatus
    is_eligible_for_issue: bool
    issue_count: int
    items: tuple[PartRequestIssuanceItemSummaryRecord, ...]


class SqlAlchemyPartIssueRepository:
    """Transaction-safe SQLAlchemy repository for M6-05 single-SHOP parts issuing."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _is_postgresql(self) -> bool:
        bind = self._db.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def _is_sqlite(self) -> bool:
        bind = self._db.get_bind()
        return bind is not None and bind.dialect.name == "sqlite"

    def _issue_header_select(self) -> Any:
        return select(
            part_issue.c.part_issue_id,
            part_issue.c.part_request_id,
            part_request.c.job_id,
            service_job.c.job_number,
            part_issue.c.issued_to_technician_id,
            technician.c.employee_code.label("issued_to_technician_employee_code"),
            AppUser.full_name.label("issued_to_technician_name"),
            part_issue.c.source_location_id,
            stock_location.c.location_name.label("source_location_name"),
            part_issue.c.destination_location_id,
            part_issue.c.issued_by_user_id,
            part_issue.c.issued_at,
            part_issue.c.notes,
        ).select_from(
            part_issue.join(
                part_request,
                part_request.c.part_request_id == part_issue.c.part_request_id,
            )
            .join(service_job, service_job.c.job_id == part_request.c.job_id)
            .join(
                technician,
                technician.c.technician_id == part_issue.c.issued_to_technician_id,
            )
            .join(AppUser, AppUser.user_id == technician.c.user_id)
            .join(
                stock_location,
                stock_location.c.stock_location_id == part_issue.c.source_location_id,
            )
        )

    def _total_issued_by_request_items(
        self,
        request_item_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, Decimal]:
        if not request_item_ids:
            return {}
        stmt = (
            select(
                part_issue_item.c.request_item_id,
                func.coalesce(func.sum(part_issue_item.c.issued_quantity), 0).label("total_issued"),
            )
            .where(part_issue_item.c.request_item_id.in_(request_item_ids))
            .group_by(part_issue_item.c.request_item_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return {row["request_item_id"]: _quantize_qty(row["total_issued"]) for row in rows}

    def _load_items_for_issues(
        self,
        issue_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, list[PartIssueItemRecord]]:
        if not issue_ids:
            return {}
        stmt = (
            select(
                part_issue_item.c.issue_item_id,
                part_issue_item.c.part_issue_id,
                part_issue_item.c.request_item_id,
                part_request_item.c.part_id,
                part.c.sku,
                part.c.part_name,
                part.c.unit_of_measure,
                part_request_item.c.requested_quantity,
                part_request_item.c.approved_quantity,
                part_issue_item.c.issued_quantity,
                stock_movement.c.movement_id,
            )
            .select_from(
                part_issue_item.join(
                    part_request_item,
                    part_request_item.c.request_item_id == part_issue_item.c.request_item_id,
                )
                .join(part, part.c.part_id == part_request_item.c.part_id)
                .outerjoin(
                    stock_movement,
                    and_(
                        stock_movement.c.issue_item_id == part_issue_item.c.issue_item_id,
                        stock_movement.c.movement_type == StockMovementType.ISSUE.value,
                    ),
                )
            )
            .where(part_issue_item.c.part_issue_id.in_(issue_ids))
            .order_by(
                part_issue_item.c.part_issue_id.asc(),
                part.c.sku.asc(),
                part_issue_item.c.issue_item_id.asc(),
            )
        )
        rows = self._db.execute(stmt).mappings().all()
        request_item_ids = list({row["request_item_id"] for row in rows})
        totals_by_req_item = self._total_issued_by_request_items(request_item_ids)

        grouped: dict[uuid.UUID, list[PartIssueItemRecord]] = {iid: [] for iid in issue_ids}
        for row in rows:
            approved_qty = _quantize_qty(row["approved_quantity"])
            total_issued = totals_by_req_item.get(row["request_item_id"], Decimal("0.000"))
            remaining = max(Decimal("0.000"), _quantize_qty(approved_qty - total_issued))
            grouped[row["part_issue_id"]].append(
                PartIssueItemRecord(
                    issue_item_id=row["issue_item_id"],
                    part_issue_id=row["part_issue_id"],
                    request_item_id=row["request_item_id"],
                    part_id=row["part_id"],
                    sku=row["sku"],
                    part_name=row["part_name"],
                    unit_of_measure=row["unit_of_measure"],
                    requested_quantity=_quantize_qty(row["requested_quantity"]),
                    approved_quantity=approved_qty,
                    issued_quantity=_quantize_qty(row["issued_quantity"]),
                    total_issued_quantity=total_issued,
                    remaining_approved_quantity=remaining,
                    movement_id=row["movement_id"],
                    shop_balance_after=None,
                )
            )
        return grouped

    def _to_issue_record(
        self,
        row: Mapping[str, Any],
        items: Sequence[PartIssueItemRecord],
    ) -> PartIssueRecord:
        issued_at = _ensure_utc(row["issued_at"])
        assert issued_at is not None
        return PartIssueRecord(
            part_issue_id=row["part_issue_id"],
            part_request_id=row["part_request_id"],
            job_id=row["job_id"],
            job_number=row["job_number"],
            issued_to_technician_id=row["issued_to_technician_id"],
            issued_to_technician_employee_code=row["issued_to_technician_employee_code"],
            issued_to_technician_name=row["issued_to_technician_name"],
            source_location_id=row["source_location_id"],
            source_location_name=row["source_location_name"],
            destination_location_id=row["destination_location_id"],
            issued_by_user_id=row["issued_by_user_id"],
            issued_at=issued_at,
            notes=row["notes"],
            items=tuple(items),
        )

    def create(
        self,
        *,
        part_request_id: uuid.UUID,
        issued_by_user_id: uuid.UUID,
        items: Sequence[PartIssueItemDraft],
        notes: str | None = None,
        reference_code: str | None = None,
        audit_callback: Callable[[PartIssueRecord], None] | None = None,
    ) -> PartIssueRecord:
        """Atomically issue approved parts from common SHOP stock with full concurrency safety.

        Single-location design (migration 0003):
        - Acquires ``FOR SHARE`` lock on the associated ``service_job`` row inside the same
          transaction and verifies ``current_status`` is in ``ELIGIBLE_ISSUE_JOB_STATUSES``
          (``ASSIGNED``, ``IN_PROGRESS``, ``ON_HOLD``) so the job cannot be completed or
          closed concurrently while parts are being issued.
        - ``part_issue.source_location_id = SHOP``, ``destination_location_id = NULL``.
        - ``stock_balance`` at ``SHOP`` decreases via CAS update (``quantity_on_hand >= 0``).
        - ``stock_movement`` records ``movement_type = 'ISSUE'``, ``from_location_id = SHOP``,
          ``to_location_id = NULL``, ``related_job_id``, and ``issue_item_id``.
        - ``audit_log`` written in the same transaction via ``audit_callback(..., commit=False)``.
        """
        if not items:
            raise BusinessRuleError(
                "At least one item is required to issue parts.",
                code="EMPTY_PART_ISSUE_ITEMS",
            )

        draft_by_req_item: dict[uuid.UUID, PartIssueItemDraft] = {}
        for entry in items:
            if entry.request_item_id in draft_by_req_item:
                raise BusinessRuleError(
                    "Duplicate request_item_id entries are not allowed within the same issue.",
                    code="DUPLICATE_REQUEST_ITEM_IN_ISSUE",
                )
            raw_qty = entry.issued_quantity
            if (
                isinstance(raw_qty, bool)
                or not isinstance(raw_qty, Decimal)
                or not raw_qty.is_finite()
                or raw_qty <= Decimal("0")
            ):
                raise BusinessRuleError(
                    "Issued quantity must be a finite decimal greater than zero.",
                    code="INVALID_ISSUED_QUANTITY",
                )
            exponent = raw_qty.as_tuple().exponent
            if isinstance(exponent, int) and exponent < -3:
                raise BusinessRuleError(
                    "Issued quantity supports at most 3 decimal places.",
                    code="INVALID_ISSUED_QUANTITY",
                )
            draft_by_req_item[entry.request_item_id] = entry

        is_pg = self._is_postgresql()
        is_sqlite = self._is_sqlite()
        request_lock_key = f"serviceflow:part_issue:request:{part_request_id}"

        try:
            with ExitStack() as lock_stack:
                # 1. Serialize same-request concurrent issues
                lock_stack.enter_context(_issue_advisory_lock(self._db, request_lock_key))

                # 2. Lock and validate part_request header & eligibility
                req_stmt = (
                    select(
                        part_request.c.part_request_id,
                        part_request.c.job_id,
                        part_request.c.requested_by_technician_id,
                        technician.c.employee_code.label("technician_employee_code"),
                        AppUser.full_name.label("technician_full_name"),
                        part_request.c.request_status,
                    )
                    .select_from(
                        part_request.join(
                            technician,
                            technician.c.technician_id == part_request.c.requested_by_technician_id,
                        ).join(AppUser, AppUser.user_id == technician.c.user_id)
                    )
                    .where(part_request.c.part_request_id == part_request_id)
                )
                if is_pg:
                    req_stmt = req_stmt.with_for_update(of=part_request)
                req_row = self._db.execute(req_stmt).mappings().one_or_none()
                if req_row is None:
                    raise NotFoundError(
                        "Parts request not found.",
                        code="PART_REQUEST_NOT_FOUND",
                    )

                if req_row["request_status"] not in _ISSUABLE_REQUEST_STATUSES:
                    raise BusinessRuleError(
                        f"Parts request in status '{req_row['request_status']}' "
                        "is not approved for issuing.",
                        code="PART_REQUEST_NOT_APPROVED",
                    )

                # 3. Lock associated service_job row (FOR SHARE) and validate job status
                #    within this transaction so the job cannot be completed or closed
                #    concurrently while parts are being issued.
                job_stmt = select(
                    service_job.c.job_id,
                    service_job.c.job_number,
                    service_job.c.current_status,
                ).where(service_job.c.job_id == req_row["job_id"])
                if is_pg:
                    job_stmt = job_stmt.with_for_update(read=True)
                job_row = self._db.execute(job_stmt).mappings().one_or_none()
                if job_row is None:
                    raise NotFoundError(
                        "Service job not found.",
                        code="SERVICE_JOB_NOT_FOUND",
                    )

                job_status: str = job_row["current_status"]
                if job_status not in ELIGIBLE_ISSUE_JOB_STATUSES:
                    raise BusinessRuleError(
                        f"Service job in status '{job_status}' is not eligible for parts issuing.",
                        code="JOB_NOT_ELIGIBLE_FOR_PART_ISSUE",
                    )
                job_number: str = job_row["job_number"]

                # 4. Check optional reference_code idempotency under request lock
                if reference_code is not None:
                    ref_prefix = f"[REF:{reference_code}]"
                    escaped_prefix = f"{_escape_like(ref_prefix.lower())}%"
                    dup_stmt = select(part_issue.c.part_issue_id).where(
                        and_(
                            part_issue.c.part_request_id == part_request_id,
                            func.lower(part_issue.c.notes).like(escaped_prefix, escape="\\"),
                        )
                    )
                    if self._db.execute(dup_stmt).first() is not None:
                        raise ConflictError(
                            f"A parts issue with reference code '{reference_code}' "
                            "has already been recorded for this request.",
                            code="DUPLICATE_PART_ISSUE",
                        )

                # 4. Validate single active common SHOP location
                shop_stmt = (
                    select(
                        stock_location.c.stock_location_id,
                        stock_location.c.location_name,
                        stock_location.c.location_type,
                        stock_location.c.is_active,
                    )
                    .where(stock_location.c.location_type == StockLocationType.SHOP.value)
                    .order_by(stock_location.c.stock_location_id.asc())
                )
                if is_pg:
                    shop_stmt = shop_stmt.with_for_update(read=True)
                shop_rows = self._db.execute(shop_stmt).mappings().all()
                if not shop_rows:
                    raise BusinessRuleError(
                        "Common SHOP stock location has not been configured.",
                        code="SHOP_LOCATION_NOT_FOUND",
                    )
                if len(shop_rows) > 1:
                    raise ConflictError(
                        "Multiple SHOP stock locations exist; expected a single common location.",
                        code="MULTIPLE_SHOP_LOCATIONS_DETECTED",
                    )
                shop_row = shop_rows[0]
                if not shop_row["is_active"]:
                    raise BusinessRuleError(
                        "Cannot issue parts from an inactive stock location.",
                        code="INACTIVE_STOCK_LOCATION",
                    )
                shop_location_id: uuid.UUID = shop_row["stock_location_id"]

                # 5. Lock target part_request_item rows & validate remaining approved qty
                target_req_item_ids = sorted(draft_by_req_item.keys())
                req_items_stmt = (
                    select(
                        part_request_item.c.request_item_id,
                        part_request_item.c.part_request_id,
                        part_request_item.c.part_id,
                        part_request_item.c.requested_quantity,
                        part_request_item.c.approved_quantity,
                        part_request_item.c.item_status,
                    )
                    .where(
                        and_(
                            part_request_item.c.part_request_id == part_request_id,
                            part_request_item.c.request_item_id.in_(target_req_item_ids),
                        )
                    )
                    .order_by(part_request_item.c.request_item_id.asc())
                )
                if is_pg:
                    req_items_stmt = req_items_stmt.with_for_update()
                req_item_rows = self._db.execute(req_items_stmt).mappings().all()
                req_items_by_id = {row["request_item_id"]: row for row in req_item_rows}

                if len(req_items_by_id) != len(target_req_item_ids):
                    raise BusinessRuleError(
                        "One or more request_item_id values do not belong to this parts request.",
                        code="INVALID_REQUEST_ITEM_ID",
                    )

                already_issued_map = self._total_issued_by_request_items(target_req_item_ids)
                validated_lines: list[tuple[Mapping[str, Any], Decimal, Decimal, Decimal]] = []
                for req_item_id in target_req_item_ids:
                    req_item_row = req_items_by_id[req_item_id]
                    if req_item_row["item_status"] not in _ISSUABLE_ITEM_STATUSES:
                        raise BusinessRuleError(
                            f"Request item '{req_item_id}' in status "
                            f"'{req_item_row['item_status']}' is not approved for issuing.",
                            code="REQUEST_ITEM_NOT_APPROVED",
                        )
                    approved_qty = _quantize_qty(req_item_row["approved_quantity"])
                    already_issued = already_issued_map.get(req_item_id, Decimal("0.000"))
                    remaining_approved = _quantize_qty(approved_qty - already_issued)
                    issue_qty = _quantize_qty(draft_by_req_item[req_item_id].issued_quantity)

                    if remaining_approved <= Decimal("0.000"):
                        raise ConflictError(
                            "No remaining approved quantity is left to issue for this item.",
                            code="NO_REMAINING_APPROVED_QUANTITY",
                        )
                    if issue_qty > remaining_approved:
                        raise BusinessRuleError(
                            "Issued quantity exceeds remaining approved quantity.",
                            code="ISSUED_QUANTITY_EXCEEDS_APPROVED",
                        )
                    validated_lines.append((req_item_row, issue_qty, already_issued, approved_qty))

                # 6. Lock parts (FOR SHARE) and SHOP stock balances (FOR UPDATE) sorted by part_id
                part_ids_sorted = sorted({row["part_id"] for row, _, _, _ in validated_lines})
                if is_sqlite:
                    for pid in part_ids_sorted:
                        lock_stack.enter_context(
                            _issue_advisory_lock(self._db, f"serviceflow:stock_balance:{pid}")
                        )

                parts_stmt = (
                    select(
                        part.c.part_id,
                        part.c.sku,
                        part.c.part_name,
                        part.c.unit_of_measure,
                        part.c.is_active,
                    )
                    .where(part.c.part_id.in_(part_ids_sorted))
                    .order_by(part.c.part_id.asc())
                )
                if is_pg:
                    parts_stmt = parts_stmt.with_for_update(read=True)
                parts_by_id = {
                    row["part_id"]: row for row in self._db.execute(parts_stmt).mappings().all()
                }
                for pid in part_ids_sorted:
                    part_row = parts_by_id.get(pid)
                    if part_row is None:
                        raise NotFoundError(
                            "Requested part does not exist in the catalogue.",
                            code="PART_NOT_FOUND",
                        )
                    if not part_row["is_active"]:
                        raise BusinessRuleError(
                            f"Inactive part '{part_row['sku']}' cannot be issued.",
                            code="INACTIVE_PART",
                        )

                bal_stmt = (
                    select(
                        stock_balance.c.part_id,
                        stock_balance.c.quantity_on_hand,
                    )
                    .where(
                        and_(
                            stock_balance.c.stock_location_id == shop_location_id,
                            stock_balance.c.part_id.in_(part_ids_sorted),
                        )
                    )
                    .order_by(stock_balance.c.part_id.asc())
                )
                if is_pg:
                    bal_stmt = bal_stmt.with_for_update()
                balances_by_part = {
                    row["part_id"]: _quantize_qty(row["quantity_on_hand"])
                    for row in self._db.execute(bal_stmt).mappings().all()
                }

                # Check sufficient stock for every line before mutating anything
                for req_item_row, issue_qty, _, _ in validated_lines:
                    pid = req_item_row["part_id"]
                    if pid not in balances_by_part:
                        raise BusinessRuleError(
                            f"Opening stock must be recorded for part '{parts_by_id[pid]['sku']}' "
                            "before issuing.",
                            code="OPENING_STOCK_REQUIRED",
                        )
                    if balances_by_part[pid] < issue_qty:
                        raise BusinessRuleError(
                            f"Insufficient SHOP stock available for part "
                            f"'{parts_by_id[pid]['sku']}'.",
                            code="INSUFFICIENT_STOCK",
                        )

                # 7. Insert part_issue header (destination_location_id = NULL)
                now_utc = datetime.now(UTC)
                issue_id = uuid.uuid4()
                stored_notes = notes
                if reference_code is not None:
                    prefix = f"[REF:{reference_code}]"
                    stored_notes = f"{prefix} {notes}" if notes else prefix

                self._db.execute(
                    insert(part_issue).values(
                        part_issue_id=issue_id,
                        part_request_id=part_request_id,
                        issued_to_technician_id=req_row["requested_by_technician_id"],
                        source_location_id=shop_location_id,
                        destination_location_id=None,
                        issued_by_user_id=issued_by_user_id,
                        issued_at=now_utc,
                        notes=stored_notes,
                    )
                )

                # 8. For each line (deterministic part_id order): insert item, CAS deduct stock,
                #    and write append-only ISSUE stock_movement
                validated_lines.sort(key=lambda entry: entry[0]["part_id"])
                created_items: list[PartIssueItemRecord] = []
                for req_item_row, issue_qty, already_issued, approved_qty in validated_lines:
                    pid: uuid.UUID = req_item_row["part_id"]
                    req_item_id: uuid.UUID = req_item_row["request_item_id"]
                    prev_stock = balances_by_part[pid]
                    new_stock = _quantize_qty(prev_stock - issue_qty)
                    if new_stock < Decimal("0.000"):
                        raise BusinessRuleError(
                            f"Insufficient SHOP stock available for part "
                            f"'{parts_by_id[pid]['sku']}'.",
                            code="INSUFFICIENT_STOCK",
                        )

                    issue_item_id = uuid.uuid4()
                    self._db.execute(
                        insert(part_issue_item).values(
                            issue_item_id=issue_item_id,
                            part_issue_id=issue_id,
                            request_item_id=req_item_id,
                            issued_quantity=issue_qty,
                        )
                    )

                    bal_update = self._db.execute(
                        update(stock_balance)
                        .where(
                            and_(
                                stock_balance.c.part_id == pid,
                                stock_balance.c.stock_location_id == shop_location_id,
                                stock_balance.c.quantity_on_hand == prev_stock,
                            )
                        )
                        .values(
                            quantity_on_hand=new_stock,
                            updated_at=now_utc,
                        )
                    )
                    if bal_update.rowcount != 1:
                        raise ConflictError(
                            "Stock balance changed concurrently; please retry.",
                            code="CONCURRENT_STOCK_UPDATE",
                        )
                    balances_by_part[pid] = new_stock

                    movement_id = uuid.uuid4()
                    movement_note = (
                        f"Part issue {issue_id} for job {job_number}"
                        if stored_notes is None
                        else f"Part issue {issue_id} for job {job_number}: {stored_notes}"
                    )
                    self._db.execute(
                        insert(stock_movement).values(
                            movement_id=movement_id,
                            part_id=pid,
                            from_location_id=shop_location_id,
                            to_location_id=None,
                            related_job_id=req_row["job_id"],
                            issue_item_id=issue_item_id,
                            consumption_id=None,
                            return_item_id=None,
                            performed_by_user_id=issued_by_user_id,
                            movement_type=StockMovementType.ISSUE.value,
                            quantity=issue_qty,
                            reference_note=movement_note,
                            created_at=now_utc,
                        )
                    )

                    total_issued = _quantize_qty(already_issued + issue_qty)
                    remaining = _quantize_qty(approved_qty - total_issued)
                    part_row = parts_by_id[pid]
                    created_items.append(
                        PartIssueItemRecord(
                            issue_item_id=issue_item_id,
                            part_issue_id=issue_id,
                            request_item_id=req_item_id,
                            part_id=pid,
                            sku=part_row["sku"],
                            part_name=part_row["part_name"],
                            unit_of_measure=part_row["unit_of_measure"],
                            requested_quantity=_quantize_qty(req_item_row["requested_quantity"]),
                            approved_quantity=approved_qty,
                            issued_quantity=issue_qty,
                            total_issued_quantity=total_issued,
                            remaining_approved_quantity=remaining,
                            movement_id=movement_id,
                            shop_balance_after=new_stock,
                        )
                    )

                created_items.sort(key=lambda entry: (entry.sku, entry.issue_item_id))
                created_record = PartIssueRecord(
                    part_issue_id=issue_id,
                    part_request_id=part_request_id,
                    job_id=req_row["job_id"],
                    job_number=job_number,
                    issued_to_technician_id=req_row["requested_by_technician_id"],
                    issued_to_technician_employee_code=req_row["technician_employee_code"],
                    issued_to_technician_name=req_row["technician_full_name"],
                    source_location_id=shop_location_id,
                    source_location_name=shop_row["location_name"],
                    destination_location_id=None,
                    issued_by_user_id=issued_by_user_id,
                    issued_at=now_utc,
                    notes=stored_notes,
                    items=tuple(created_items),
                )

                # 9. Write audit log inside the same transaction
                if audit_callback is not None:
                    audit_callback(created_record)

                self._db.commit()
                return created_record
        except IntegrityError as exc:
            self._db.rollback()
            constraint_name, error_message = _extract_integrity_details(exc)
            lowered = f"{constraint_name or ''} {error_message}".lower()
            if "quantity_on_hand" in lowered:
                raise BusinessRuleError(
                    "Stock quantity cannot become negative.",
                    code="INSUFFICIENT_STOCK",
                ) from exc
            if "uq_part_issue_item" in lowered or "unique" in lowered:
                raise ConflictError(
                    "Duplicate request item entry within the same parts issue.",
                    code="DUPLICATE_REQUEST_ITEM_IN_ISSUE",
                ) from exc
            raise ConflictError(
                "Parts issue could not be saved due to a data integrity constraint.",
                code="PART_ISSUE_INTEGRITY_ERROR",
            ) from exc
        except Exception:
            self._db.rollback()
            raise

    def list_issues(
        self,
        *,
        part_request_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        technician_id: uuid.UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartIssueRecord], int]:
        """Return paginated part issues with job, technician, location, and item history."""
        conditions = []
        if part_request_id is not None:
            conditions.append(part_issue.c.part_request_id == part_request_id)
        if job_id is not None:
            conditions.append(part_request.c.job_id == job_id)
        if technician_id is not None:
            conditions.append(part_issue.c.issued_to_technician_id == technician_id)

        count_base = part_issue.join(
            part_request, part_request.c.part_request_id == part_issue.c.part_request_id
        )
        total_stmt = select(func.count()).select_from(count_base)
        headers_stmt = self._issue_header_select()
        if conditions:
            where_clause = and_(*conditions)
            total_stmt = total_stmt.where(where_clause)
            headers_stmt = headers_stmt.where(where_clause)

        total = int(self._db.execute(total_stmt).scalar_one())
        if total == 0:
            return [], 0

        offset = (page - 1) * page_size
        headers_stmt = (
            headers_stmt.order_by(
                desc(part_issue.c.issued_at),
                desc(part_issue.c.part_issue_id),
            )
            .offset(offset)
            .limit(page_size)
        )
        header_rows = self._db.execute(headers_stmt).mappings().all()
        issue_ids = [row["part_issue_id"] for row in header_rows]
        items_by_issue = self._load_items_for_issues(issue_ids)

        return [
            self._to_issue_record(row, items_by_issue.get(row["part_issue_id"], ()))
            for row in header_rows
        ], total

    def get_by_id(self, part_issue_id: uuid.UUID) -> PartIssueRecord | None:
        """Fetch a single part issue by ID."""
        stmt = self._issue_header_select().where(part_issue.c.part_issue_id == part_issue_id)
        header_row = self._db.execute(stmt).mappings().one_or_none()
        if header_row is None:
            return None
        items_by_issue = self._load_items_for_issues([part_issue_id])
        return self._to_issue_record(header_row, items_by_issue.get(part_issue_id, ()))

    def get_request_issuance_summary(
        self,
        part_request_id: uuid.UUID,
    ) -> PartRequestIssuanceSummaryRecord | None:
        """Return approved vs total issued vs remaining approved quantities for a request."""
        req_stmt = (
            select(
                part_request.c.part_request_id,
                part_request.c.job_id,
                service_job.c.job_number,
                service_job.c.current_status.label("job_status"),
                part_request.c.requested_by_technician_id,
                technician.c.employee_code.label("technician_employee_code"),
                AppUser.full_name.label("technician_full_name"),
                part_request.c.request_status,
            )
            .select_from(
                part_request.join(service_job, service_job.c.job_id == part_request.c.job_id)
                .join(
                    technician,
                    technician.c.technician_id == part_request.c.requested_by_technician_id,
                )
                .join(AppUser, AppUser.user_id == technician.c.user_id)
            )
            .where(part_request.c.part_request_id == part_request_id)
        )
        req_row = self._db.execute(req_stmt).mappings().one_or_none()
        if req_row is None:
            return None

        items_stmt = (
            select(
                part_request_item.c.request_item_id,
                part_request_item.c.part_id,
                part.c.sku,
                part.c.part_name,
                part.c.unit_of_measure,
                part_request_item.c.item_status,
                part_request_item.c.requested_quantity,
                part_request_item.c.approved_quantity,
            )
            .select_from(
                part_request_item.join(part, part.c.part_id == part_request_item.c.part_id)
            )
            .where(part_request_item.c.part_request_id == part_request_id)
            .order_by(part.c.sku.asc(), part_request_item.c.request_item_id.asc())
        )
        item_rows = self._db.execute(items_stmt).mappings().all()
        req_item_ids = [row["request_item_id"] for row in item_rows]
        issued_map = self._total_issued_by_request_items(req_item_ids)

        issue_count = int(
            self._db.execute(
                select(func.count())
                .select_from(part_issue)
                .where(part_issue.c.part_request_id == part_request_id)
            ).scalar_one()
        )

        summary_items: list[PartRequestIssuanceItemSummaryRecord] = []
        has_remaining = False
        for row in item_rows:
            approved_qty = _quantize_qty(row["approved_quantity"])
            total_issued = issued_map.get(row["request_item_id"], Decimal("0.000"))
            remaining = max(Decimal("0.000"), _quantize_qty(approved_qty - total_issued))
            if row["item_status"] in _ISSUABLE_ITEM_STATUSES and remaining > Decimal("0.000"):
                has_remaining = True
            summary_items.append(
                PartRequestIssuanceItemSummaryRecord(
                    request_item_id=row["request_item_id"],
                    part_id=row["part_id"],
                    sku=row["sku"],
                    part_name=row["part_name"],
                    unit_of_measure=row["unit_of_measure"],
                    item_status=PartRequestItemStatus(row["item_status"]),
                    requested_quantity=_quantize_qty(row["requested_quantity"]),
                    approved_quantity=approved_qty,
                    total_issued_quantity=total_issued,
                    remaining_approved_quantity=remaining,
                )
            )

        is_eligible = (
            req_row["request_status"] in _ISSUABLE_REQUEST_STATUSES
            and req_row["job_status"] in ELIGIBLE_ISSUE_JOB_STATUSES
            and has_remaining
        )
        return PartRequestIssuanceSummaryRecord(
            part_request_id=req_row["part_request_id"],
            job_id=req_row["job_id"],
            job_number=req_row["job_number"],
            requested_by_technician_id=req_row["requested_by_technician_id"],
            requested_by_technician_employee_code=req_row["technician_employee_code"],
            requested_by_technician_name=req_row["technician_full_name"],
            request_status=PartRequestStatus(req_row["request_status"]),
            is_eligible_for_issue=is_eligible,
            issue_count=issue_count,
            items=tuple(summary_items),
        )
