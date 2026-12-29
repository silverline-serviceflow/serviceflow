"""Business logic for service job payment recording & summaries (M5-07 / KAN-323)."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.service_job import JobStatus
from app.repositories.payments import (
    ZERO_AMOUNT,
    JobCostSnapshot,
    JobPaymentSummary,
    PaymentJobGateway,
    PaymentMethod,
    PaymentRecord,
    PaymentRepository,
    PaymentStatus,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord

_ALLOWED_CREATE_STATUSES = frozenset({PaymentStatus.PENDING, PaymentStatus.COMPLETED})
_PAYMENT_TRANSITIONS: dict[PaymentStatus, frozenset[PaymentStatus]] = {
    PaymentStatus.PENDING: frozenset(
        {PaymentStatus.COMPLETED, PaymentStatus.FAILED, PaymentStatus.VOID}
    ),
    PaymentStatus.COMPLETED: frozenset({PaymentStatus.REFUNDED, PaymentStatus.VOID}),
    PaymentStatus.FAILED: frozenset(),
    PaymentStatus.REFUNDED: frozenset(),
    PaymentStatus.VOID: frozenset(),
}


class PaymentService:
    """Authorized operations for recording, updating, and summarizing job payments."""

    def __init__(
        self,
        payment_repo: PaymentRepository,
        job_gateway: PaymentJobGateway,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._payments = payment_repo
        self._jobs = job_gateway
        self._audit_repo = audit_repo

    def _check_overpayment(self, job: JobCostSnapshot, additional_amount: Decimal) -> None:
        if job.final_cost is None:
            return
        paid_so_far = self._payments.get_completed_total(job.job_id)
        if paid_so_far + additional_amount > job.final_cost:
            raise BusinessRuleError(
                "Payment amount exceeds the remaining balance for this job.",
                code="PAYMENT_EXCEEDS_FINAL_COST",
            )

    def record_payment(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID,
        amount: Decimal,
        payment_method: PaymentMethod,
        payment_status: PaymentStatus = PaymentStatus.COMPLETED,
        transaction_reference: str | None = None,
        paid_at: datetime | None = None,
        client_ip: str | None = None,
    ) -> PaymentRecord:
        """Record a full or partial payment for a non-cancelled service job."""
        if amount <= ZERO_AMOUNT:
            raise BusinessRuleError(
                "Payment amount must be greater than zero.", code="INVALID_AMOUNT"
            )
        if payment_status not in _ALLOWED_CREATE_STATUSES:
            raise BusinessRuleError(
                f"New payments must start as PENDING or COMPLETED (got {payment_status}).",
                code="INVALID_PAYMENT_STATUS",
            )

        with self._payments.atomic():
            job = self._jobs.lock_job(job_id)
            if job is None:
                self._jobs.rollback()
                raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
            if job.current_status == JobStatus.CANCELLED:
                self._jobs.rollback()
                raise BusinessRuleError(
                    "Cannot record payments for a cancelled service job.",
                    code="INVALID_JOB_STATUS",
                )
            if payment_status == PaymentStatus.COMPLETED:
                try:
                    self._check_overpayment(job, amount)
                except Exception:
                    self._jobs.rollback()
                    raise

            effective_paid_at = (
                paid_at
                if paid_at is not None
                else (datetime.now(UTC) if payment_status == PaymentStatus.COMPLETED else None)
            )
            created = self._payments.create(
                job_id=job_id,
                received_by_user_id=actor.user_id,
                amount=amount,
                payment_method=payment_method,
                payment_status=payment_status,
                transaction_reference=transaction_reference,
                paid_at=effective_paid_at,
            )

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="PAYMENT_RECORDED",
                entity_type="payment",
                entity_id=created.payment_id,
                new_values={
                    "job_id": str(job_id),
                    "amount": str(created.amount),
                    "payment_method": created.payment_method.value,
                    "payment_status": created.payment_status.value,
                    "transaction_reference": created.transaction_reference,
                },
                ip_address=client_ip,
            )
        return created

    def get_payment(self, payment_id: UUID) -> PaymentRecord:
        """Fetch a single payment record or raise 404."""
        record = self._payments.get_by_id(payment_id)
        if record is None:
            raise NotFoundError("Payment record not found.", code="PAYMENT_NOT_FOUND")
        return record

    def list_payments(
        self,
        *,
        job_id: UUID | None = None,
        payment_status: PaymentStatus | None = None,
        payment_method: PaymentMethod | None = None,
    ) -> list[PaymentRecord]:
        """List payments matching optional filters."""
        return self._payments.list_payments(
            job_id=job_id,
            payment_status=payment_status,
            payment_method=payment_method,
        )

    def list_job_payments(self, job_id: UUID) -> list[PaymentRecord]:
        """List all payments for an existing service job."""
        if self._jobs.get_job(job_id) is None:
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
        return self._payments.list_payments(job_id=job_id)

    def get_job_payment_summary(self, job_id: UUID) -> JobPaymentSummary:
        """Return aggregated COMPLETED payment totals and closure eligibility for a job."""
        job = self._jobs.get_job(job_id)
        if job is None:
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")

        all_payments = self._payments.list_payments(job_id=job_id)
        completed_total = sum(
            (p.amount for p in all_payments if p.payment_status == PaymentStatus.COMPLETED),
            ZERO_AMOUNT,
        ).quantize(Decimal("0.01"))
        if job.final_cost is None:
            remaining: Decimal | None = None
            fully_paid = False
        elif job.final_cost == ZERO_AMOUNT:
            remaining = ZERO_AMOUNT
            fully_paid = True
        else:
            remaining = max(job.final_cost - completed_total, ZERO_AMOUNT).quantize(Decimal("0.01"))
            fully_paid = completed_total >= job.final_cost

        return JobPaymentSummary(
            job_id=job_id,
            final_cost=job.final_cost,
            total_completed_paid=completed_total,
            remaining_balance=remaining,
            is_fully_paid=fully_paid,
            payment_count=len(all_payments),
        )

    def update_payment_status(
        self,
        *,
        actor: StaffUserRecord,
        payment_id: UUID,
        payment_status: PaymentStatus,
        transaction_reference: str | None = None,
        paid_at: datetime | None = None,
        client_ip: str | None = None,
    ) -> PaymentRecord:
        """Transition payment status preserving the full financial ledger."""
        with self._payments.atomic():
            initial = self._payments.get_by_id(payment_id)
            if initial is None:
                self._jobs.rollback()
                raise NotFoundError("Payment record not found.", code="PAYMENT_NOT_FOUND")

            # Lock service_job FIRST (same order as record_payment) to prevent deadlocks,
            # then lock the payment row FOR UPDATE to prevent stale concurrent transitions.
            job = self._jobs.lock_job(initial.job_id)
            if job is None:
                self._jobs.rollback()
                raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")

            previous = self._payments.lock_by_id(payment_id)
            if previous is None:
                self._jobs.rollback()
                raise NotFoundError("Payment record not found.", code="PAYMENT_NOT_FOUND")

            if payment_status not in _PAYMENT_TRANSITIONS[previous.payment_status]:
                self._jobs.rollback()
                raise BusinessRuleError(
                    f"Cannot transition payment from {previous.payment_status} "
                    f"to {payment_status}.",
                    code="INVALID_PAYMENT_STATUS",
                )

            if payment_status == PaymentStatus.COMPLETED:
                if job.current_status == JobStatus.CANCELLED:
                    self._jobs.rollback()
                    raise BusinessRuleError(
                        "Cannot complete payments for a cancelled service job.",
                        code="INVALID_JOB_STATUS",
                    )
                try:
                    self._check_overpayment(job, previous.amount)
                except Exception:
                    self._jobs.rollback()
                    raise

            effective_paid_at = (
                paid_at
                if paid_at is not None
                else (
                    datetime.now(UTC)
                    if payment_status == PaymentStatus.COMPLETED and previous.paid_at is None
                    else None
                )
            )
            updated = self._payments.update_status(
                payment_id,
                payment_status=payment_status,
                paid_at=effective_paid_at,
                transaction_reference=transaction_reference,
            )
            if updated is None:
                self._jobs.rollback()
                raise NotFoundError("Payment record not found.", code="PAYMENT_NOT_FOUND")

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="PAYMENT_STATUS_UPDATED",
                entity_type="payment",
                entity_id=payment_id,
                old_values={"payment_status": previous.payment_status.value},
                new_values={
                    "payment_status": updated.payment_status.value,
                    "transaction_reference": updated.transaction_reference,
                },
                ip_address=client_ip,
            )
        return updated
