"""Repository protocols, adapters, and M4-07 helper queries for payments (M5-07 / KAN-323).

Maps directly to the approved `payment` table in `app.models.domain`.
No schema or Alembic migration changes are required for M5-07.
"""

from __future__ import annotations

import contextlib
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Protocol

from sqlalchemy import RowMapping, and_, func, insert, select, update
from sqlalchemy.orm import Session

from app.models.domain import payment as payment_table
from app.models.domain import service_job as service_job_table
from app.models.service_job import JobStatus

ZERO_AMOUNT = Decimal("0.00")


class PaymentMethod(StrEnum):
    """Approved payment methods matching the `payment` CHECK constraint."""

    CASH = "CASH"
    CARD = "CARD"
    BANK_TRANSFER = "BANK_TRANSFER"
    OTHER = "OTHER"


class PaymentStatus(StrEnum):
    """Approved payment lifecycle statuses matching the `payment` CHECK constraint."""

    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REFUNDED = "REFUNDED"
    VOID = "VOID"


@dataclass(frozen=True, slots=True)
class PaymentRecord:
    """Domain record mirroring the `payment` table."""

    payment_id: uuid.UUID
    job_id: uuid.UUID
    received_by_user_id: uuid.UUID
    amount: Decimal
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    transaction_reference: str | None
    paid_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class JobCostSnapshot:
    """Minimal job status and final_cost snapshot needed for payment checks."""

    job_id: uuid.UUID
    current_status: JobStatus
    final_cost: Decimal | None


@dataclass(frozen=True, slots=True)
class JobPaymentSummary:
    """Aggregated payment state for a service job (used by M4-07 closure checks)."""

    job_id: uuid.UUID
    final_cost: Decimal | None
    total_completed_paid: Decimal
    remaining_balance: Decimal | None
    is_fully_paid: bool
    payment_count: int


def get_completed_payment_total(db: Session, job_id: uuid.UUID) -> Decimal:
    """Return total `COMPLETED` payments recorded for `job_id` (`0.00` if none).

    Excludes `PENDING`, `FAILED`, `REFUNDED`, and `VOID` payments. Intended as a
    reusable helper for `M4-07` job-closure validation.
    """
    stmt = select(func.coalesce(func.sum(payment_table.c.amount), ZERO_AMOUNT)).where(
        and_(
            payment_table.c.job_id == job_id,
            payment_table.c.payment_status == PaymentStatus.COMPLETED.value,
        )
    )
    total = db.execute(stmt).scalar_one()
    return Decimal(total).quantize(Decimal("0.01"))


def is_job_fully_paid(db: Session, job_id: uuid.UUID, final_cost: Decimal | None) -> bool:
    """Return True when `final_cost == 0` or `COMPLETED` payments cover `final_cost`."""
    if final_cost is None:
        return False
    if final_cost == ZERO_AMOUNT:
        return True
    return get_completed_payment_total(db, job_id) >= final_cost


class PaymentJobGateway(Protocol):
    """Boundary reading/locking `service_job` status and `final_cost` for M5-07."""

    def get_job(self, job_id: uuid.UUID) -> JobCostSnapshot | None:
        """Return a read-only job snapshot, or None if not found."""

    def lock_job(self, job_id: uuid.UUID) -> JobCostSnapshot | None:
        """Lock the `service_job` row for the current transaction and return its snapshot."""

    def rollback(self) -> None:
        """Roll back the current transaction on validation failure."""


class InMemoryPaymentJobGateway:
    """Thread-safe in-memory PaymentJobGateway for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[uuid.UUID, JobCostSnapshot] = {}

    def seed_job(
        self,
        job_id: uuid.UUID,
        status: JobStatus,
        final_cost: Decimal | None = None,
    ) -> None:
        with self._lock:
            self._jobs[job_id] = JobCostSnapshot(
                job_id=job_id,
                current_status=status,
                final_cost=final_cost,
            )

    def get_job(self, job_id: uuid.UUID) -> JobCostSnapshot | None:
        with self._lock:
            return self._jobs.get(job_id)

    def lock_job(self, job_id: uuid.UUID) -> JobCostSnapshot | None:
        return self.get_job(job_id)

    def rollback(self) -> None:
        return None


class SqlAlchemyPaymentJobGateway:
    """PostgreSQL gateway querying and row-locking `service_job`."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def get_job(self, job_id: uuid.UUID) -> JobCostSnapshot | None:
        stmt = select(
            service_job_table.c.job_id,
            service_job_table.c.current_status,
            service_job_table.c.final_cost,
        ).where(service_job_table.c.job_id == job_id)
        row = self._db.execute(stmt).mappings().first()
        if row is None:
            return None
        return JobCostSnapshot(
            job_id=row["job_id"],
            current_status=JobStatus(row["current_status"]),
            final_cost=(
                Decimal(row["final_cost"]).quantize(Decimal("0.01"))
                if row["final_cost"] is not None
                else None
            ),
        )

    def lock_job(self, job_id: uuid.UUID) -> JobCostSnapshot | None:
        stmt = (
            select(
                service_job_table.c.job_id,
                service_job_table.c.current_status,
                service_job_table.c.final_cost,
            )
            .where(service_job_table.c.job_id == job_id)
            .with_for_update()
        )
        row = self._db.execute(stmt).mappings().first()
        if row is None:
            return None
        return JobCostSnapshot(
            job_id=row["job_id"],
            current_status=JobStatus(row["current_status"]),
            final_cost=(
                Decimal(row["final_cost"]).quantize(Decimal("0.01"))
                if row["final_cost"] is not None
                else None
            ),
        )

    def rollback(self) -> None:
        self._db.rollback()


class PaymentRepository(Protocol):
    """Persistence contract for service job payments (M5-07)."""

    def atomic(self) -> contextlib.AbstractContextManager[None]:
        """Return a context manager serializing in-memory multi-step checks (no-op in SQL)."""

    def get_by_id(self, payment_id: uuid.UUID) -> PaymentRecord | None:
        """Fetch a payment record by UUID."""

    def lock_by_id(self, payment_id: uuid.UUID) -> PaymentRecord | None:
        """Lock and fetch a payment record for the current transaction (`FOR UPDATE` in SQL)."""

    def list_payments(
        self,
        *,
        job_id: uuid.UUID | None = None,
        payment_status: PaymentStatus | None = None,
        payment_method: PaymentMethod | None = None,
    ) -> list[PaymentRecord]:
        """List payment records matching optional filters newest first."""

    def get_completed_total(self, job_id: uuid.UUID) -> Decimal:
        """Return total COMPLETED payment amount for `job_id`."""

    def create(
        self,
        *,
        job_id: uuid.UUID,
        received_by_user_id: uuid.UUID,
        amount: Decimal,
        payment_method: PaymentMethod,
        payment_status: PaymentStatus,
        transaction_reference: str | None = None,
        paid_at: datetime | None = None,
    ) -> PaymentRecord:
        """Persist a new payment record."""

    def update_status(
        self,
        payment_id: uuid.UUID,
        *,
        payment_status: PaymentStatus,
        paid_at: datetime | None = None,
        transaction_reference: str | None = None,
    ) -> PaymentRecord | None:
        """Update status (and optional paid_at / reference) on an existing payment."""


class InMemoryPaymentRepository:
    """Thread-safe in-memory PaymentRepository for isolated unit and API tests."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._records: dict[uuid.UUID, PaymentRecord] = {}

    @contextlib.contextmanager
    def atomic(self) -> Iterator[None]:
        with self._lock:
            yield

    def get_by_id(self, payment_id: uuid.UUID) -> PaymentRecord | None:
        with self._lock:
            return self._records.get(payment_id)

    def lock_by_id(self, payment_id: uuid.UUID) -> PaymentRecord | None:
        with self._lock:
            return self._records.get(payment_id)

    def list_payments(
        self,
        *,
        job_id: uuid.UUID | None = None,
        payment_status: PaymentStatus | None = None,
        payment_method: PaymentMethod | None = None,
    ) -> list[PaymentRecord]:
        with self._lock:
            items = list(self._records.values())
        if job_id is not None:
            items = [r for r in items if r.job_id == job_id]
        if payment_status is not None:
            items = [r for r in items if r.payment_status == payment_status]
        if payment_method is not None:
            items = [r for r in items if r.payment_method == payment_method]
        items.sort(key=lambda r: (r.created_at, str(r.payment_id)), reverse=True)
        return items

    def get_completed_total(self, job_id: uuid.UUID) -> Decimal:
        with self._lock:
            total = sum(
                (
                    r.amount
                    for r in self._records.values()
                    if r.job_id == job_id and r.payment_status == PaymentStatus.COMPLETED
                ),
                ZERO_AMOUNT,
            )
        return total.quantize(Decimal("0.01"))

    def create(
        self,
        *,
        job_id: uuid.UUID,
        received_by_user_id: uuid.UUID,
        amount: Decimal,
        payment_method: PaymentMethod,
        payment_status: PaymentStatus,
        transaction_reference: str | None = None,
        paid_at: datetime | None = None,
    ) -> PaymentRecord:
        now = datetime.now(UTC)
        record = PaymentRecord(
            payment_id=uuid.uuid4(),
            job_id=job_id,
            received_by_user_id=received_by_user_id,
            amount=amount.quantize(Decimal("0.01")),
            payment_method=payment_method,
            payment_status=payment_status,
            transaction_reference=transaction_reference,
            paid_at=paid_at,
            created_at=now,
        )
        with self._lock:
            self._records[record.payment_id] = record
        return record

    def update_status(
        self,
        payment_id: uuid.UUID,
        *,
        payment_status: PaymentStatus,
        paid_at: datetime | None = None,
        transaction_reference: str | None = None,
    ) -> PaymentRecord | None:
        with self._lock:
            existing = self._records.get(payment_id)
            if existing is None:
                return None
            updated = replace(
                existing,
                payment_status=payment_status,
                paid_at=paid_at if paid_at is not None else existing.paid_at,
                transaction_reference=(
                    transaction_reference
                    if transaction_reference is not None
                    else existing.transaction_reference
                ),
            )
            self._records[payment_id] = updated
            return updated


def _row_to_record(row: RowMapping) -> PaymentRecord:
    return PaymentRecord(
        payment_id=row["payment_id"],
        job_id=row["job_id"],
        received_by_user_id=row["received_by_user_id"],
        amount=Decimal(row["amount"]).quantize(Decimal("0.01")),
        payment_method=PaymentMethod(row["payment_method"]),
        payment_status=PaymentStatus(row["payment_status"]),
        transaction_reference=row["transaction_reference"],
        paid_at=row["paid_at"],
        created_at=row["created_at"],
    )


class SqlAlchemyPaymentRepository:
    """PostgreSQL SQLAlchemy repository bound to approved `payment` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def atomic(self) -> contextlib.AbstractContextManager[None]:
        # PostgreSQL serializes concurrent writes via SELECT ... FOR UPDATE row locks.
        return contextlib.nullcontext()

    def get_by_id(self, payment_id: uuid.UUID) -> PaymentRecord | None:
        stmt = select(payment_table).where(payment_table.c.payment_id == payment_id)
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def lock_by_id(self, payment_id: uuid.UUID) -> PaymentRecord | None:
        stmt = (
            select(payment_table).where(payment_table.c.payment_id == payment_id).with_for_update()
        )
        row = self._db.execute(stmt).mappings().first()
        return _row_to_record(row) if row is not None else None

    def list_payments(
        self,
        *,
        job_id: uuid.UUID | None = None,
        payment_status: PaymentStatus | None = None,
        payment_method: PaymentMethod | None = None,
    ) -> list[PaymentRecord]:
        filters = []
        if job_id is not None:
            filters.append(payment_table.c.job_id == job_id)
        if payment_status is not None:
            filters.append(payment_table.c.payment_status == payment_status.value)
        if payment_method is not None:
            filters.append(payment_table.c.payment_method == payment_method.value)
        stmt = (
            select(payment_table)
            .where(and_(*filters) if filters else True)
            .order_by(payment_table.c.created_at.desc(), payment_table.c.payment_id)
        )
        rows = self._db.execute(stmt).mappings().all()
        return [_row_to_record(row) for row in rows]

    def get_completed_total(self, job_id: uuid.UUID) -> Decimal:
        return get_completed_payment_total(self._db, job_id)

    def create(
        self,
        *,
        job_id: uuid.UUID,
        received_by_user_id: uuid.UUID,
        amount: Decimal,
        payment_method: PaymentMethod,
        payment_status: PaymentStatus,
        transaction_reference: str | None = None,
        paid_at: datetime | None = None,
    ) -> PaymentRecord:
        try:
            stmt = (
                insert(payment_table)
                .values(
                    job_id=job_id,
                    received_by_user_id=received_by_user_id,
                    amount=amount.quantize(Decimal("0.01")),
                    payment_method=payment_method.value,
                    payment_status=payment_status.value,
                    transaction_reference=transaction_reference,
                    paid_at=paid_at,
                )
                .returning(*payment_table.c)
            )
            row = self._db.execute(stmt).mappings().one()
            record = _row_to_record(row)
            self._db.commit()
            return record
        except Exception:
            self._db.rollback()
            raise

    def update_status(
        self,
        payment_id: uuid.UUID,
        *,
        payment_status: PaymentStatus,
        paid_at: datetime | None = None,
        transaction_reference: str | None = None,
    ) -> PaymentRecord | None:
        try:
            values: dict[str, object] = {"payment_status": payment_status.value}
            if paid_at is not None:
                values["paid_at"] = paid_at
            if transaction_reference is not None:
                values["transaction_reference"] = transaction_reference
            stmt = (
                update(payment_table)
                .where(payment_table.c.payment_id == payment_id)
                .values(**values)
                .returning(*payment_table.c)
            )
            row = self._db.execute(stmt).mappings().first()
            if row is None:
                self._db.rollback()
                return None
            record = _row_to_record(row)
            self._db.commit()
            return record
        except Exception:
            self._db.rollback()
            raise
