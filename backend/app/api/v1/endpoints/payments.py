"""Service job payment recording and summary endpoints (M5-07 / KAN-323)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.dependencies import PaymentRecorderDep, PaymentServiceDep, require_permissions
from app.core.rbac import Permission
from app.repositories.payments import PaymentMethod, PaymentStatus
from app.repositories.staff_users import StaffUserRecord
from app.schemas.payments import (
    JobPaymentSummaryResponse,
    PaymentCreate,
    PaymentResponse,
    PaymentStatusUpdate,
)

router = APIRouter(tags=["Payments"])

PaymentViewerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.PAYMENTS_VIEW)),
]


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post(
    "/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
)
def record_payment(
    payload: PaymentCreate,
    request: Request,
    actor: PaymentRecorderDep,
    service: PaymentServiceDep,
) -> PaymentResponse:
    """Record a full or partial payment against a service job (Manager / Front Desk)."""
    record = service.record_payment(
        actor=actor,
        job_id=payload.job_id,
        amount=payload.amount,
        payment_method=payload.payment_method,
        payment_status=payload.payment_status,
        transaction_reference=payload.transaction_reference,
        paid_at=payload.paid_at,
        client_ip=_client_ip(request),
    )
    return PaymentResponse.model_validate(record)


@router.get("/payments", response_model=list[PaymentResponse])
def list_payments(
    _actor: PaymentViewerDep,
    service: PaymentServiceDep,
    job_id: Annotated[UUID | None, Query()] = None,
    payment_status: Annotated[PaymentStatus | None, Query()] = None,
    payment_method: Annotated[PaymentMethod | None, Query()] = None,
) -> list[PaymentResponse]:
    """List recorded payments with optional filters (Manager / Front Desk)."""
    records = service.list_payments(
        job_id=job_id,
        payment_status=payment_status,
        payment_method=payment_method,
    )
    return [PaymentResponse.model_validate(r) for r in records]


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(
    payment_id: UUID,
    _actor: PaymentViewerDep,
    service: PaymentServiceDep,
) -> PaymentResponse:
    """Retrieve a single payment record (Manager / Front Desk)."""
    return PaymentResponse.model_validate(service.get_payment(payment_id))


@router.patch("/payments/{payment_id}/status", response_model=PaymentResponse)
def update_payment_status(
    payment_id: UUID,
    payload: PaymentStatusUpdate,
    request: Request,
    actor: PaymentRecorderDep,
    service: PaymentServiceDep,
) -> PaymentResponse:
    """Transition payment status preserving the financial ledger (Manager / Front Desk)."""
    updated = service.update_payment_status(
        actor=actor,
        payment_id=payment_id,
        payment_status=payload.payment_status,
        transaction_reference=payload.transaction_reference,
        paid_at=payload.paid_at,
        client_ip=_client_ip(request),
    )
    return PaymentResponse.model_validate(updated)


@router.get("/service-jobs/{job_id}/payments", response_model=list[PaymentResponse])
def list_job_payments(
    job_id: UUID,
    _actor: PaymentViewerDep,
    service: PaymentServiceDep,
) -> list[PaymentResponse]:
    """List all payments linked to a service job (Manager / Front Desk)."""
    return [PaymentResponse.model_validate(r) for r in service.list_job_payments(job_id)]


@router.get(
    "/service-jobs/{job_id}/payment-summary",
    response_model=JobPaymentSummaryResponse,
)
def get_job_payment_summary(
    job_id: UUID,
    _actor: PaymentViewerDep,
    service: PaymentServiceDep,
) -> JobPaymentSummaryResponse:
    """Return aggregated COMPLETED payment totals and closure eligibility for a job."""
    return JobPaymentSummaryResponse.model_validate(service.get_job_payment_summary(job_id))
