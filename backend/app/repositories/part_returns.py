"""SQLAlchemy Core repository for M6-07 transactional unused and damaged parts returns."""

import threading
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, and_, case, cast, desc, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.core.rbac import StaffRole
from app.models.domain import (
    part,
    part_consumption,
    part_issue,
    part_issue_item,
    part_request,
    part_request_item,
    part_return,
    part_return_item,
    service_job,
    stock_balance,
    stock_location,
    stock_movement,
    technician,
)
from app.models.security import AppUser, Role, UserRole
from app.schemas.part_returns import MAX_RETURN_QUANTITY, PartReturnItemCondition
from app.schemas.stock import StockLocationType, StockMovementType

_QTY_QUANTUM = Decimal("0.001")
ELIGIBLE_RETURN_JOB_STATUSES: frozenset[str] = frozenset(
    {"ASSIGNED", "IN_PROGRESS", "ON_HOLD", "COMPLETED", "CANCELLED"}
)
_SQLITE_LOCK_REGISTRY_GUARD = threading.Lock()
_SQLITE_RETURN_LOCKS: dict[str, threading.Lock] = {}


def _get_sqlite_lock(lock_key: str) -> threading.Lock:
    with _SQLITE_LOCK_REGISTRY_GUARD:
        lock = _SQLITE_RETURN_LOCKS.get(lock_key)
        if lock is None:
            lock = threading.Lock()
            _SQLITE_RETURN_LOCKS[lock_key] = lock
        return lock


@contextmanager
def _return_advisory_lock(db: Session, lock_key: str) -> Iterator[None]:
    """Serialize return writes via 64-bit PG advisory xact lock (or local lock on SQLite)."""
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
class TechnicianIdentityRecord:
    """Minimal projection of a staff user's linked technician profile."""

    technician_id: uuid.UUID
    user_id: uuid.UUID
    employee_code: str
    employment_status: str


@dataclass(frozen=True, slots=True)
class PartReturnItemDraft:
    """Validated return line draft passed from service to repository."""

    issue_item_id: uuid.UUID
    returned_quantity: Decimal
    item_condition: PartReturnItemCondition
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class PartReturnItemRecord:
    """Read-only representation of a persisted part_return_item line."""

    return_item_id: uuid.UUID
    part_return_id: uuid.UUID
    issue_item_id: uuid.UUID
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    returned_quantity: Decimal
    item_condition: PartReturnItemCondition
    restocked_to_shop: bool
    movement_id: uuid.UUID | None
    movement_type: StockMovementType | None
    shop_balance_after: Decimal | None
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal
    notes: str | None


@dataclass(frozen=True, slots=True)
class PartReturnRecord:
    """Read-only representation of a persisted part_return header with items."""

    part_return_id: uuid.UUID
    part_issue_id: uuid.UUID
    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    job_status: str
    returned_by_technician_id: uuid.UUID
    returned_by_technician_employee_code: str
    returned_by_technician_name: str
    received_by_user_id: uuid.UUID
    received_by_user_name: str
    returned_at: datetime
    notes: str | None
    items: tuple[PartReturnItemRecord, ...]


@dataclass(frozen=True, slots=True)
class PartIssueReturnableItemRecord:
    """Read-only per-item issued/consumed/returned/outstanding breakdown."""

    issue_item_id: uuid.UUID
    part_id: uuid.UUID
    sku: str
    part_name: str
    unit_of_measure: str
    issued_quantity: Decimal
    total_consumed_quantity: Decimal
    returned_good_quantity: Decimal
    returned_damaged_quantity: Decimal
    returned_defective_quantity: Decimal
    total_returned_quantity: Decimal
    outstanding_quantity: Decimal


@dataclass(frozen=True, slots=True)
class PartIssueReturnableSummaryRecord:
    """Read-only return eligibility and item summary for a part issue batch."""

    part_issue_id: uuid.UUID
    part_request_id: uuid.UUID
    job_id: uuid.UUID
    job_number: str
    job_status: str
    issued_to_technician_id: uuid.UUID
    issued_to_technician_employee_code: str
    issued_to_technician_name: str
    is_eligible_for_return: bool
    return_count: int
    items: tuple[PartIssueReturnableItemRecord, ...]


class SqlAlchemyPartReturnRepository:
    """Transaction-safe SQLAlchemy repository for M6-07 unused and damaged parts returns."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def _is_postgresql(self) -> bool:
        bind = self._db.get_bind()
        return bind is not None and bind.dialect.name == "postgresql"

    def get_technician_by_user_id(self, user_id: uuid.UUID) -> TechnicianIdentityRecord | None:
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
        return TechnicianIdentityRecord(
            technician_id=row["technician_id"],
            user_id=row["user_id"],
            employee_code=row["employee_code"],
            employment_status=row["employment_status"],
        )

    def _totals_for_issue_items(
        self,
        issue_item_ids: Sequence[uuid.UUID],
    ) -> tuple[dict[uuid.UUID, Decimal], dict[uuid.UUID, Decimal], dict[uuid.UUID, Decimal]]:
        if not issue_item_ids:
            return {}, {}, {}

        consumed_rows = (
            self._db.execute(
                select(
                    part_consumption.c.issue_item_id,
                    func.coalesce(func.sum(part_consumption.c.consumed_quantity), 0).label("total"),
                )
                .where(part_consumption.c.issue_item_id.in_(issue_item_ids))
                .group_by(part_consumption.c.issue_item_id)
            )
            .mappings()
            .all()
        )
        returned_rows = (
            self._db.execute(
                select(
                    part_return_item.c.issue_item_id,
                    func.coalesce(func.sum(part_return_item.c.returned_quantity), 0).label("total"),
                )
                .where(part_return_item.c.issue_item_id.in_(issue_item_ids))
                .group_by(part_return_item.c.issue_item_id)
            )
            .mappings()
            .all()
        )
        adjusted_rows = (
            self._db.execute(
                select(
                    stock_movement.c.issue_item_id,
                    func.coalesce(func.sum(stock_movement.c.quantity), 0).label("total"),
                )
                .where(
                    and_(
                        stock_movement.c.issue_item_id.in_(issue_item_ids),
                        stock_movement.c.consumption_id.is_(None),
                        stock_movement.c.return_item_id.is_(None),
                        stock_movement.c.movement_type.in_(
                            [StockMovementType.ADJUSTMENT.value, StockMovementType.DAMAGE.value]
                        ),
                    )
                )
                .group_by(stock_movement.c.issue_item_id)
            )
            .mappings()
            .all()
        )
        consumed_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in consumed_rows}
        returned_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in returned_rows}
        adjusted_map = {row["issue_item_id"]: _quantize_qty(row["total"]) for row in adjusted_rows}
        return consumed_map, returned_map, adjusted_map

    def _returned_by_condition_for_issue_items(
        self,
        issue_item_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[Decimal, Decimal, Decimal]]:
        if not issue_item_ids:
            return {}
        rows = (
            self._db.execute(
                select(
                    part_return_item.c.issue_item_id,
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    part_return_item.c.item_condition
                                    == PartReturnItemCondition.GOOD.value,
                                    part_return_item.c.returned_quantity,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("good_total"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    part_return_item.c.item_condition
                                    == PartReturnItemCondition.DAMAGED.value,
                                    part_return_item.c.returned_quantity,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("damaged_total"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    part_return_item.c.item_condition
                                    == PartReturnItemCondition.DEFECTIVE.value,
                                    part_return_item.c.returned_quantity,
                                ),
                                else_=0,
                            )
                        ),
                        0,
                    ).label("defective_total"),
                )
                .where(part_return_item.c.issue_item_id.in_(issue_item_ids))
                .group_by(part_return_item.c.issue_item_id)
            )
            .mappings()
            .all()
        )
        return {
            row["issue_item_id"]: (
                _quantize_qty(row["good_total"]),
                _quantize_qty(row["damaged_total"]),
                _quantize_qty(row["defective_total"]),
            )
            for row in rows
        }

    def _return_header_select(self) -> Any:
        tech_user = AppUser.__table__.alias("tech_app_user")
        recv_user = AppUser.__table__.alias("recv_app_user")
        return select(
            part_return.c.part_return_id,
            part_return.c.part_issue_id,
            part_issue.c.part_request_id,
            part_request.c.job_id,
            service_job.c.job_number,
            service_job.c.current_status.label("job_status"),
            part_return.c.returned_by_technician_id,
            technician.c.employee_code.label("returned_by_technician_employee_code"),
            tech_user.c.full_name.label("returned_by_technician_name"),
            part_return.c.received_by_user_id,
            recv_user.c.full_name.label("received_by_user_name"),
            part_return.c.returned_at,
            part_return.c.notes,
        ).select_from(
            part_return.join(
                part_issue,
                part_issue.c.part_issue_id == part_return.c.part_issue_id,
            )
            .join(
                part_request,
                part_request.c.part_request_id == part_issue.c.part_request_id,
            )
            .join(service_job, service_job.c.job_id == part_request.c.job_id)
            .join(
                technician,
                technician.c.technician_id == part_return.c.returned_by_technician_id,
            )
            .join(tech_user, tech_user.c.user_id == technician.c.user_id)
            .join(recv_user, recv_user.c.user_id == part_return.c.received_by_user_id)
        )

    def _load_items_for_returns(
        self,
        return_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, list[PartReturnItemRecord]]:
        if not return_ids:
            return {}
        stmt = (
            select(
                part_return_item.c.return_item_id,
                part_return_item.c.part_return_id,
                part_return_item.c.issue_item_id,
                part_request_item.c.part_id,
                part.c.sku,
                part.c.part_name,
                part.c.unit_of_measure,
                part_return_item.c.returned_quantity,
                part_return_item.c.item_condition,
                part_return_item.c.notes,
                part_issue_item.c.issued_quantity,
                stock_movement.c.movement_id,
                stock_movement.c.movement_type,
            )
            .select_from(
                part_return_item.join(
                    part_issue_item,
                    part_issue_item.c.issue_item_id == part_return_item.c.issue_item_id,
                )
                .join(
                    part_request_item,
                    part_request_item.c.request_item_id == part_issue_item.c.request_item_id,
                )
                .join(part, part.c.part_id == part_request_item.c.part_id)
                .outerjoin(
                    stock_movement,
                    and_(
                        stock_movement.c.return_item_id == part_return_item.c.return_item_id,
                        stock_movement.c.movement_type.in_(
                            [StockMovementType.RETURN.value, StockMovementType.DAMAGE.value]
                        ),
                    ),
                )
            )
            .where(part_return_item.c.part_return_id.in_(return_ids))
            .order_by(
                part_return_item.c.part_return_id.asc(),
                part.c.sku.asc(),
                part_return_item.c.item_condition.asc(),
                part_return_item.c.return_item_id.asc(),
            )
        )
        rows = self._db.execute(stmt).mappings().all()
        issue_item_ids = list({row["issue_item_id"] for row in rows})
        consumed_map, returned_map, adjusted_map = self._totals_for_issue_items(issue_item_ids)

        grouped: dict[uuid.UUID, list[PartReturnItemRecord]] = {rid: [] for rid in return_ids}
        for row in rows:
            cond = PartReturnItemCondition(row["item_condition"])
            issued_qty = _quantize_qty(row["issued_quantity"])
            total_consumed = consumed_map.get(row["issue_item_id"], Decimal("0.000"))
            total_returned = returned_map.get(row["issue_item_id"], Decimal("0.000"))
            total_adjusted = adjusted_map.get(row["issue_item_id"], Decimal("0.000"))
            outstanding = max(
                Decimal("0.000"),
                _quantize_qty(issued_qty - total_consumed - total_returned - total_adjusted),
            )
            mv_type = StockMovementType(row["movement_type"]) if row["movement_type"] else None
            grouped[row["part_return_id"]].append(
                PartReturnItemRecord(
                    return_item_id=row["return_item_id"],
                    part_return_id=row["part_return_id"],
                    issue_item_id=row["issue_item_id"],
                    part_id=row["part_id"],
                    sku=row["sku"],
                    part_name=row["part_name"],
                    unit_of_measure=row["unit_of_measure"],
                    returned_quantity=_quantize_qty(row["returned_quantity"]),
                    item_condition=cond,
                    restocked_to_shop=(cond == PartReturnItemCondition.GOOD),
                    movement_id=row["movement_id"],
                    movement_type=mv_type,
                    shop_balance_after=None,
                    issued_quantity=issued_qty,
                    total_consumed_quantity=total_consumed,
                    total_returned_quantity=total_returned,
                    outstanding_quantity=outstanding,
                    notes=row["notes"],
                )
            )
        return grouped

    def _to_return_record(
        self,
        header_row: Mapping[str, Any],
        items: Sequence[PartReturnItemRecord],
    ) -> PartReturnRecord:
        returned_at = _ensure_utc(header_row["returned_at"])
        assert returned_at is not None
        return PartReturnRecord(
            part_return_id=header_row["part_return_id"],
            part_issue_id=header_row["part_issue_id"],
            part_request_id=header_row["part_request_id"],
            job_id=header_row["job_id"],
            job_number=header_row["job_number"],
            job_status=header_row["job_status"],
            returned_by_technician_id=header_row["returned_by_technician_id"],
            returned_by_technician_employee_code=header_row["returned_by_technician_employee_code"],
            returned_by_technician_name=header_row["returned_by_technician_name"],
            received_by_user_id=header_row["received_by_user_id"],
            received_by_user_name=header_row["received_by_user_name"],
            returned_at=returned_at,
            notes=header_row["notes"],
            items=tuple(items),
        )

    def _validate_receiving_manager(
        self,
        receiver_user_id: uuid.UUID,
        *,
        is_explicit: bool,
    ) -> tuple[uuid.UUID, str]:
        """Verify the receiving user exists, is active, and holds StaffRole.MANAGER."""
        user_row = (
            self._db.execute(
                select(AppUser.user_id, AppUser.full_name, AppUser.is_active).where(
                    AppUser.user_id == receiver_user_id
                )
            )
            .mappings()
            .one_or_none()
        )
        if user_row is None:
            raise NotFoundError(
                "Receiving staff user not found.",
                code="RECEIVING_USER_NOT_FOUND",
            )

        role_names = set(
            self._db.scalars(
                select(Role.role_name)
                .select_from(
                    UserRole.__table__.join(Role.__table__, UserRole.role_id == Role.role_id)
                )
                .where(UserRole.user_id == receiver_user_id)
            ).all()
        )
        if not user_row["is_active"] or StaffRole.MANAGER.value not in role_names:
            if is_explicit:
                raise BusinessRuleError(
                    "Returned parts must be received by an active Manager.",
                    code="INVALID_RECEIVING_USER",
                )
            raise BusinessRuleError(
                "The original issuing Manager is no longer active; please specify an "
                "active received_by_user_id.",
                code="RECEIVING_USER_REQUIRED",
            )
        return user_row["user_id"], user_row["full_name"]

    def create(
        self,
        *,
        technician_user_id: uuid.UUID,
        part_issue_id: uuid.UUID,
        items: Sequence[PartReturnItemDraft],
        received_by_user_id: uuid.UUID | None = None,
        notes: str | None = None,
        reference_code: str | None = None,
        audit_callback: Callable[[PartReturnRecord], None] | None = None,
    ) -> PartReturnRecord:
        """Atomically record unused/damaged/defective returns and update stock/movements.

        Single common SHOP stock policy:
        - ``GOOD`` returns restock the common ``SHOP`` ``stock_balance`` and write a
          ``RETURN`` movement (``from_location_id=NULL, to_location_id=SHOP``).
        - ``DAMAGED`` and ``DEFECTIVE`` returns NEVER increase usable ``SHOP``
          ``stock_balance``; they write a ``DAMAGE`` movement
          (``from_location_id=SHOP, to_location_id=NULL``) and reduce technician
          outstanding accountability (BR-019).
        """
        if not items:
            raise BusinessRuleError(
                "At least one return item is required.",
                code="EMPTY_RETURN_ITEMS",
            )

        seen_pairs: set[tuple[uuid.UUID, PartReturnItemCondition]] = set()
        validated_items: list[PartReturnItemDraft] = []
        for draft in items:
            pair = (draft.issue_item_id, draft.item_condition)
            if pair in seen_pairs:
                raise BusinessRuleError(
                    "Duplicate (issue_item_id, item_condition) entries are not allowed "
                    "within the same return.",
                    code="DUPLICATE_RETURN_ITEM_CONDITION",
                )
            seen_pairs.add(pair)
            if (
                isinstance(draft.returned_quantity, bool)
                or not isinstance(draft.returned_quantity, Decimal)
                or not draft.returned_quantity.is_finite()
                or draft.returned_quantity <= Decimal("0")
            ):
                raise BusinessRuleError(
                    "Returned quantity must be a finite decimal greater than zero.",
                    code="INVALID_RETURNED_QUANTITY",
                )
            exponent = draft.returned_quantity.as_tuple().exponent
            if isinstance(exponent, int) and exponent < -3:
                raise BusinessRuleError(
                    "Returned quantity supports at most 3 decimal places.",
                    code="INVALID_RETURNED_QUANTITY",
                )
            validated_items.append(
                PartReturnItemDraft(
                    issue_item_id=draft.issue_item_id,
                    returned_quantity=_quantize_qty(draft.returned_quantity),
                    item_condition=draft.item_condition,
                    notes=draft.notes,
                )
            )

        is_pg = self._is_postgresql()
        issue_lock_key = f"serviceflow:part_return:issue:{part_issue_id}"
        sorted_issue_item_ids = sorted({item.issue_item_id for item in validated_items})

        try:
            with ExitStack() as lock_stack:
                lock_stack.enter_context(_return_advisory_lock(self._db, issue_lock_key))
                for item_id in sorted_issue_item_ids:
                    lock_stack.enter_context(
                        _return_advisory_lock(
                            self._db, f"serviceflow:part_return:issue_item:{item_id}"
                        )
                    )

                # 1. Lock & validate authenticated technician profile
                tech_stmt = (
                    select(
                        technician.c.technician_id,
                        technician.c.user_id,
                        technician.c.employee_code,
                        technician.c.employment_status,
                        AppUser.full_name.label("technician_full_name"),
                    )
                    .select_from(technician.join(AppUser, AppUser.user_id == technician.c.user_id))
                    .where(technician.c.user_id == technician_user_id)
                )
                if is_pg:
                    tech_stmt = tech_stmt.with_for_update(read=True, of=technician)
                tech_row = self._db.execute(tech_stmt).mappings().one_or_none()
                if tech_row is None:
                    raise ForbiddenError(
                        "An active technician profile is required to record parts returns.",
                        code="TECHNICIAN_PROFILE_REQUIRED",
                    )
                if tech_row["employment_status"] != "ACTIVE":
                    raise ForbiddenError(
                        "Only active technicians can record parts returns.",
                        code="TECHNICIAN_NOT_ACTIVE",
                    )
                technician_id: uuid.UUID = tech_row["technician_id"]

                # 2. Load & lock part_issue header + linked request/job
                issue_stmt = (
                    select(
                        part_issue.c.part_issue_id,
                        part_issue.c.part_request_id,
                        part_issue.c.issued_to_technician_id,
                        part_issue.c.source_location_id,
                        part_issue.c.issued_by_user_id,
                        part_request.c.job_id,
                        service_job.c.job_number,
                        service_job.c.current_status.label("job_status"),
                    )
                    .select_from(
                        part_issue.join(
                            part_request,
                            part_request.c.part_request_id == part_issue.c.part_request_id,
                        ).join(service_job, service_job.c.job_id == part_request.c.job_id)
                    )
                    .where(part_issue.c.part_issue_id == part_issue_id)
                )
                if is_pg:
                    issue_stmt = issue_stmt.with_for_update(read=True, of=part_issue)
                issue_row = self._db.execute(issue_stmt).mappings().one_or_none()
                if issue_row is None:
                    raise NotFoundError(
                        "Parts issue record not found.",
                        code="PART_ISSUE_NOT_FOUND",
                    )

                # 3. Ownership check BEFORE leaking job status or balances
                if issue_row["issued_to_technician_id"] != technician_id:
                    raise ForbiddenError(
                        "You can only return parts that were issued to you.",
                        code="PART_ISSUE_NOT_OWNED_BY_TECHNICIAN",
                    )

                # 4. Validate job status eligibility (CLOSED rejected; CANCELLED/COMPLETED allowed)
                job_status: str = issue_row["job_status"]
                if job_status not in ELIGIBLE_RETURN_JOB_STATUSES:
                    raise BusinessRuleError(
                        f"Service job in status '{job_status}' is not eligible for parts returns.",
                        code="JOB_NOT_ELIGIBLE_FOR_RETURN",
                    )

                # 5. Validate receiving Manager
                target_receiver_id = (
                    received_by_user_id
                    if received_by_user_id is not None
                    else issue_row["issued_by_user_id"]
                )
                resolved_receiver_id, resolved_receiver_name = self._validate_receiving_manager(
                    target_receiver_id,
                    is_explicit=(received_by_user_id is not None),
                )

                # 6. Check optional reference_code idempotency under lock
                if reference_code is not None:
                    ref_prefix = f"[REF:{reference_code}]"
                    escaped_prefix = f"{_escape_like(ref_prefix.lower())}%"
                    dup_stmt = select(part_return.c.part_return_id).where(
                        and_(
                            part_return.c.part_issue_id == part_issue_id,
                            func.lower(part_return.c.notes).like(escaped_prefix, escape="\\"),
                        )
                    )
                    if self._db.execute(dup_stmt).first() is not None:
                        raise ConflictError(
                            f"A return with reference code '{reference_code}' has already been "
                            "recorded for this part issue.",
                            code="DUPLICATE_PART_RETURN",
                        )

                # 7. Lock targeted part_issue_item rows FOR UPDATE in deterministic order
                line_stmt = (
                    select(
                        part_issue_item.c.issue_item_id,
                        part_issue_item.c.part_issue_id,
                        part_issue_item.c.issued_quantity,
                        part_request_item.c.part_id,
                        part.c.sku,
                        part.c.part_name,
                        part.c.unit_of_measure,
                    )
                    .select_from(
                        part_issue_item.join(
                            part_request_item,
                            part_request_item.c.request_item_id
                            == part_issue_item.c.request_item_id,
                        ).join(part, part.c.part_id == part_request_item.c.part_id)
                    )
                    .where(
                        and_(
                            part_issue_item.c.part_issue_id == part_issue_id,
                            part_issue_item.c.issue_item_id.in_(sorted_issue_item_ids),
                        )
                    )
                    .order_by(part_issue_item.c.issue_item_id.asc())
                )
                if is_pg:
                    line_stmt = line_stmt.with_for_update(of=part_issue_item)
                line_rows = {
                    row["issue_item_id"]: row
                    for row in self._db.execute(line_stmt).mappings().all()
                }
                missing_items = [iid for iid in sorted_issue_item_ids if iid not in line_rows]
                if missing_items:
                    raise BusinessRuleError(
                        "One or more issue_item_id values do not belong to this part issue.",
                        code="INVALID_ISSUE_ITEM_ID",
                    )

                # 8. Validate BR-019 outstanding quantities across cumulative lines per issue_item
                consumed_map, prev_returned_map, adjusted_map = self._totals_for_issue_items(
                    sorted_issue_item_ids
                )
                batch_qty_by_issue_item: dict[uuid.UUID, Decimal] = {}
                for draft in validated_items:
                    batch_qty_by_issue_item[draft.issue_item_id] = _quantize_qty(
                        batch_qty_by_issue_item.get(draft.issue_item_id, Decimal("0.000"))
                        + draft.returned_quantity
                    )

                for iid in sorted_issue_item_ids:
                    issued_qty = _quantize_qty(line_rows[iid]["issued_quantity"])
                    prev_consumed = consumed_map.get(iid, Decimal("0.000"))
                    prev_returned = prev_returned_map.get(iid, Decimal("0.000"))
                    prev_adjusted = adjusted_map.get(iid, Decimal("0.000"))
                    outstanding_before = _quantize_qty(
                        issued_qty - prev_consumed - prev_returned - prev_adjusted
                    )
                    if outstanding_before <= Decimal("0.000"):
                        raise ConflictError(
                            "No outstanding issued quantity remains to return for this item.",
                            code="NO_OUTSTANDING_QUANTITY",
                        )
                    if batch_qty_by_issue_item[iid] > outstanding_before:
                        raise BusinessRuleError(
                            "Returned quantity exceeds outstanding issued quantity.",
                            code="RETURNED_QUANTITY_EXCEEDS_OUTSTANDING",
                        )

                # 9. Lock SHOP stock_location & stock_balance FOR UPDATE only for GOOD items
                source_shop_id: uuid.UUID = issue_row["source_location_id"]
                good_qty_by_part: dict[uuid.UUID, Decimal] = {}
                for draft in validated_items:
                    if draft.item_condition == PartReturnItemCondition.GOOD:
                        part_id = line_rows[draft.issue_item_id]["part_id"]
                        good_qty_by_part[part_id] = _quantize_qty(
                            good_qty_by_part.get(part_id, Decimal("0.000"))
                            + draft.returned_quantity
                        )

                current_shop_balances: dict[uuid.UUID, Decimal] = {}
                if good_qty_by_part:
                    loc_stmt = select(
                        stock_location.c.stock_location_id,
                        stock_location.c.location_type,
                        stock_location.c.is_active,
                    ).where(stock_location.c.stock_location_id == source_shop_id)
                    if is_pg:
                        loc_stmt = loc_stmt.with_for_update(read=True)
                    loc_row = self._db.execute(loc_stmt).mappings().one_or_none()
                    if loc_row is None or loc_row["location_type"] != StockLocationType.SHOP.value:
                        raise BusinessRuleError(
                            "Common SHOP stock location is missing.",
                            code="SHOP_LOCATION_NOT_FOUND",
                        )
                    if not loc_row["is_active"]:
                        raise BusinessRuleError(
                            "Common SHOP stock location is inactive.",
                            code="INACTIVE_STOCK_LOCATION",
                        )

                    sorted_good_part_ids = sorted(good_qty_by_part.keys())
                    bal_stmt = (
                        select(
                            stock_balance.c.part_id,
                            stock_balance.c.quantity_on_hand,
                        )
                        .where(
                            and_(
                                stock_balance.c.stock_location_id == source_shop_id,
                                stock_balance.c.part_id.in_(sorted_good_part_ids),
                            )
                        )
                        .order_by(stock_balance.c.part_id.asc())
                    )
                    if is_pg:
                        bal_stmt = bal_stmt.with_for_update()
                    bal_rows = {
                        row["part_id"]: _quantize_qty(row["quantity_on_hand"])
                        for row in self._db.execute(bal_stmt).mappings().all()
                    }
                    for pid in sorted_good_part_ids:
                        if pid not in bal_rows:
                            raise BusinessRuleError(
                                "Opening stock balance is missing at the common SHOP location.",
                                code="OPENING_STOCK_REQUIRED",
                            )
                        projected = _quantize_qty(bal_rows[pid] + good_qty_by_part[pid])
                        if projected > MAX_RETURN_QUANTITY:
                            raise BusinessRuleError(
                                "Restocking exceeds the maximum allowed stock balance.",
                                code="STOCK_BALANCE_OVERFLOW",
                            )
                        current_shop_balances[pid] = bal_rows[pid]

                # 10. Insert part_return, part_return_item, stock_balance (GOOD only), movements
                now_utc = datetime.now(UTC)
                part_return_id = uuid.uuid4()
                stored_notes = notes
                if reference_code is not None:
                    prefix = f"[REF:{reference_code}]"
                    stored_notes = f"{prefix} {notes}" if notes else prefix

                self._db.execute(
                    insert(part_return).values(
                        part_return_id=part_return_id,
                        part_issue_id=part_issue_id,
                        returned_by_technician_id=technician_id,
                        received_by_user_id=resolved_receiver_id,
                        returned_at=now_utc,
                        notes=stored_notes,
                    )
                )

                created_item_records: list[PartReturnItemRecord] = []
                for draft in validated_items:
                    line = line_rows[draft.issue_item_id]
                    part_id = line["part_id"]
                    return_item_id = uuid.uuid4()
                    self._db.execute(
                        insert(part_return_item).values(
                            return_item_id=return_item_id,
                            part_return_id=part_return_id,
                            issue_item_id=draft.issue_item_id,
                            returned_quantity=draft.returned_quantity,
                            item_condition=draft.item_condition.value,
                            notes=draft.notes,
                        )
                    )

                    movement_id = uuid.uuid4()
                    is_good = draft.item_condition == PartReturnItemCondition.GOOD
                    shop_balance_after: Decimal | None = None
                    if is_good:
                        prev_bal = current_shop_balances[part_id]
                        new_bal = _quantize_qty(prev_bal + draft.returned_quantity)
                        cas_result = self._db.execute(
                            update(stock_balance)
                            .where(
                                and_(
                                    stock_balance.c.part_id == part_id,
                                    stock_balance.c.stock_location_id == source_shop_id,
                                    stock_balance.c.quantity_on_hand == prev_bal,
                                )
                            )
                            .values(quantity_on_hand=new_bal, updated_at=now_utc)
                        )
                        if cas_result.rowcount != 1:
                            raise ConflictError(
                                "Concurrent stock balance update detected while restocking return.",
                                code="CONCURRENT_STOCK_UPDATE",
                            )
                        current_shop_balances[part_id] = new_bal
                        shop_balance_after = new_bal

                        mv_type = StockMovementType.RETURN
                        from_loc: uuid.UUID | None = None
                        to_loc: uuid.UUID | None = source_shop_id
                        mv_note = (
                            f"Part return {part_return_id} (GOOD, restocked to SHOP) "
                            f"for job {issue_row['job_number']}"
                        )
                    else:
                        # DAMAGED / DEFECTIVE: never added back to usable SHOP stock_balance
                        mv_type = StockMovementType.DAMAGE
                        from_loc = source_shop_id
                        to_loc = None
                        mv_note = (
                            f"Part return {part_return_id} ({draft.item_condition.value}, "
                            f"non-restocked) for job {issue_row['job_number']}"
                        )

                    if draft.notes:
                        mv_note = f"{mv_note}: {draft.notes}"

                    self._db.execute(
                        insert(stock_movement).values(
                            movement_id=movement_id,
                            part_id=part_id,
                            from_location_id=from_loc,
                            to_location_id=to_loc,
                            related_job_id=issue_row["job_id"],
                            issue_item_id=draft.issue_item_id,
                            consumption_id=None,
                            return_item_id=return_item_id,
                            performed_by_user_id=technician_user_id,
                            movement_type=mv_type.value,
                            quantity=draft.returned_quantity,
                            reference_note=mv_note,
                            created_at=now_utc,
                        )
                    )

                    issued_qty = _quantize_qty(line["issued_quantity"])
                    total_consumed = consumed_map.get(draft.issue_item_id, Decimal("0.000"))
                    total_returned = _quantize_qty(
                        prev_returned_map.get(draft.issue_item_id, Decimal("0.000"))
                        + batch_qty_by_issue_item[draft.issue_item_id]
                    )
                    total_adjusted = adjusted_map.get(draft.issue_item_id, Decimal("0.000"))
                    outstanding_after = max(
                        Decimal("0.000"),
                        _quantize_qty(
                            issued_qty - total_consumed - total_returned - total_adjusted
                        ),
                    )
                    created_item_records.append(
                        PartReturnItemRecord(
                            return_item_id=return_item_id,
                            part_return_id=part_return_id,
                            issue_item_id=draft.issue_item_id,
                            part_id=part_id,
                            sku=line["sku"],
                            part_name=line["part_name"],
                            unit_of_measure=line["unit_of_measure"],
                            returned_quantity=draft.returned_quantity,
                            item_condition=draft.item_condition,
                            restocked_to_shop=is_good,
                            movement_id=movement_id,
                            movement_type=mv_type,
                            shop_balance_after=shop_balance_after,
                            issued_quantity=issued_qty,
                            total_consumed_quantity=total_consumed,
                            total_returned_quantity=total_returned,
                            outstanding_quantity=outstanding_after,
                            notes=draft.notes,
                        )
                    )

                created_record = PartReturnRecord(
                    part_return_id=part_return_id,
                    part_issue_id=part_issue_id,
                    part_request_id=issue_row["part_request_id"],
                    job_id=issue_row["job_id"],
                    job_number=issue_row["job_number"],
                    job_status=job_status,
                    returned_by_technician_id=technician_id,
                    returned_by_technician_employee_code=tech_row["employee_code"],
                    returned_by_technician_name=tech_row["technician_full_name"],
                    received_by_user_id=resolved_receiver_id,
                    received_by_user_name=resolved_receiver_name,
                    returned_at=now_utc,
                    notes=stored_notes,
                    items=tuple(created_item_records),
                )

                if audit_callback is not None:
                    audit_callback(created_record)

                self._db.commit()
                return created_record
        except IntegrityError as exc:
            self._db.rollback()
            constraint_name, error_message = _extract_integrity_details(exc)
            lowered = f"{constraint_name or ''} {error_message}".lower()
            if "returned_quantity" in lowered:
                raise BusinessRuleError(
                    "Returned quantity must be greater than zero.",
                    code="INVALID_RETURNED_QUANTITY",
                ) from exc
            if "item_condition" in lowered:
                raise BusinessRuleError(
                    "Item condition must be GOOD, DAMAGED, or DEFECTIVE.",
                    code="INVALID_ITEM_CONDITION",
                ) from exc
            raise ConflictError(
                "Parts return could not be saved due to a data integrity constraint.",
                code="PART_RETURN_INTEGRITY_ERROR",
            ) from exc
        except Exception:
            self._db.rollback()
            raise

    def list_returns(
        self,
        *,
        technician_id: uuid.UUID | None = None,
        part_issue_id: uuid.UUID | None = None,
        issue_item_id: uuid.UUID | None = None,
        job_id: uuid.UUID | None = None,
        item_condition: PartReturnItemCondition | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartReturnRecord], int]:
        """Return paginated part_return records with optional role and entity filters."""
        conditions = []
        if technician_id is not None:
            conditions.append(part_return.c.returned_by_technician_id == technician_id)
        if part_issue_id is not None:
            conditions.append(part_return.c.part_issue_id == part_issue_id)
        if job_id is not None:
            conditions.append(part_request.c.job_id == job_id)
        if issue_item_id is not None or item_condition is not None:
            item_conds = [part_return_item.c.part_return_id == part_return.c.part_return_id]
            if issue_item_id is not None:
                item_conds.append(part_return_item.c.issue_item_id == issue_item_id)
            if item_condition is not None:
                item_conds.append(part_return_item.c.item_condition == item_condition.value)
            conditions.append(
                select(part_return_item.c.return_item_id).where(and_(*item_conds)).exists()
            )

        count_base = part_return.join(
            part_issue, part_issue.c.part_issue_id == part_return.c.part_issue_id
        ).join(part_request, part_request.c.part_request_id == part_issue.c.part_request_id)

        total_stmt = select(func.count()).select_from(count_base)
        rows_stmt = self._return_header_select()
        if conditions:
            where_clause = and_(*conditions)
            total_stmt = total_stmt.where(where_clause)
            rows_stmt = rows_stmt.where(where_clause)

        total = int(self._db.execute(total_stmt).scalar_one())
        if total == 0:
            return [], 0

        offset = (page - 1) * page_size
        header_rows = (
            self._db.execute(
                rows_stmt.order_by(
                    desc(part_return.c.returned_at),
                    desc(part_return.c.part_return_id),
                )
                .offset(offset)
                .limit(page_size)
            )
            .mappings()
            .all()
        )
        return_ids = [row["part_return_id"] for row in header_rows]
        items_by_return = self._load_items_for_returns(return_ids)
        return [
            self._to_return_record(row, items_by_return.get(row["part_return_id"], []))
            for row in header_rows
        ], total

    def get_by_id(
        self,
        part_return_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
    ) -> PartReturnRecord | None:
        """Fetch a single part_return header with items, optionally scoped to one technician."""
        conditions = [part_return.c.part_return_id == part_return_id]
        if technician_id is not None:
            conditions.append(part_return.c.returned_by_technician_id == technician_id)
        header_row = (
            self._db.execute(self._return_header_select().where(and_(*conditions)))
            .mappings()
            .one_or_none()
        )
        if header_row is None:
            return None
        items_by_return = self._load_items_for_returns([part_return_id])
        return self._to_return_record(header_row, items_by_return.get(part_return_id, []))

    def get_issue_returnable_summary(
        self,
        part_issue_id: uuid.UUID,
        *,
        technician_id: uuid.UUID | None = None,
    ) -> PartIssueReturnableSummaryRecord | None:
        """Return issued/consumed/returned/outstanding summary for a part issue batch."""
        conditions = [part_issue.c.part_issue_id == part_issue_id]
        if technician_id is not None:
            conditions.append(part_issue.c.issued_to_technician_id == technician_id)

        header_stmt = (
            select(
                part_issue.c.part_issue_id,
                part_issue.c.part_request_id,
                part_request.c.job_id,
                service_job.c.job_number,
                service_job.c.current_status.label("job_status"),
                part_issue.c.issued_to_technician_id,
                technician.c.employee_code.label("issued_to_technician_employee_code"),
                AppUser.full_name.label("issued_to_technician_name"),
            )
            .select_from(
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
            )
            .where(and_(*conditions))
        )
        header_row = self._db.execute(header_stmt).mappings().one_or_none()
        if header_row is None:
            return None

        line_rows = (
            self._db.execute(
                select(
                    part_issue_item.c.issue_item_id,
                    part_request_item.c.part_id,
                    part.c.sku,
                    part.c.part_name,
                    part.c.unit_of_measure,
                    part_issue_item.c.issued_quantity,
                )
                .select_from(
                    part_issue_item.join(
                        part_request_item,
                        part_request_item.c.request_item_id == part_issue_item.c.request_item_id,
                    ).join(part, part.c.part_id == part_request_item.c.part_id)
                )
                .where(part_issue_item.c.part_issue_id == part_issue_id)
                .order_by(part.c.sku.asc(), part_issue_item.c.issue_item_id.asc())
            )
            .mappings()
            .all()
        )
        issue_item_ids = [row["issue_item_id"] for row in line_rows]
        consumed_map, returned_map, adjusted_map = self._totals_for_issue_items(issue_item_ids)
        cond_map = self._returned_by_condition_for_issue_items(issue_item_ids)

        return_count = int(
            self._db.execute(
                select(func.count())
                .select_from(part_return)
                .where(part_return.c.part_issue_id == part_issue_id)
            ).scalar_one()
        )

        item_summaries: list[PartIssueReturnableItemRecord] = []
        any_outstanding = False
        for row in line_rows:
            iid = row["issue_item_id"]
            issued_qty = _quantize_qty(row["issued_quantity"])
            total_consumed = consumed_map.get(iid, Decimal("0.000"))
            total_returned = returned_map.get(iid, Decimal("0.000"))
            total_adjusted = adjusted_map.get(iid, Decimal("0.000"))
            good_qty, damaged_qty, defective_qty = cond_map.get(
                iid, (Decimal("0.000"), Decimal("0.000"), Decimal("0.000"))
            )
            outstanding = max(
                Decimal("0.000"),
                _quantize_qty(issued_qty - total_consumed - total_returned - total_adjusted),
            )
            if outstanding > Decimal("0.000"):
                any_outstanding = True
            item_summaries.append(
                PartIssueReturnableItemRecord(
                    issue_item_id=iid,
                    part_id=row["part_id"],
                    sku=row["sku"],
                    part_name=row["part_name"],
                    unit_of_measure=row["unit_of_measure"],
                    issued_quantity=issued_qty,
                    total_consumed_quantity=total_consumed,
                    returned_good_quantity=good_qty,
                    returned_damaged_quantity=damaged_qty,
                    returned_defective_quantity=defective_qty,
                    total_returned_quantity=total_returned,
                    outstanding_quantity=outstanding,
                )
            )

        is_eligible = header_row["job_status"] in ELIGIBLE_RETURN_JOB_STATUSES and any_outstanding
        return PartIssueReturnableSummaryRecord(
            part_issue_id=header_row["part_issue_id"],
            part_request_id=header_row["part_request_id"],
            job_id=header_row["job_id"],
            job_number=header_row["job_number"],
            job_status=header_row["job_status"],
            issued_to_technician_id=header_row["issued_to_technician_id"],
            issued_to_technician_employee_code=header_row["issued_to_technician_employee_code"],
            issued_to_technician_name=header_row["issued_to_technician_name"],
            is_eligible_for_return=is_eligible,
            return_count=return_count,
            items=tuple(item_summaries),
        )
