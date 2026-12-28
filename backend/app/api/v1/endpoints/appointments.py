"""Field-service appointment scheduling endpoints (M5-05 / KAN-287)."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.dependencies import AppointmentServiceDep, JobAssignerDep, require_roles
from app.core.rbac import StaffRole
from app.repositories.appointments import CustomerConfirmationStatus, VisitStatus
from app.schemas.appointments import (
    AppointmentCreate,
    AppointmentResponse,
    AppointmentUpdate,
)

router = APIRouter(tags=["Appointments"])

APPOINTMENT_READERS = Depends(require_roles(StaffRole.MANAGER, StaffRole.FRONT_DESK))


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post(
    "/appointments",
    response_model=AppointmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_appointment(
    payload: AppointmentCreate,
    request: Request,
    actor: JobAssignerDep,
    service: AppointmentServiceDep,
) -> AppointmentResponse:
    """Schedule a conflict-free appointment for a technician and job (Manager only)."""
    record = service.create_appointment(
        actor=actor,
        job_id=payload.job_id,
        technician_id=payload.technician_id,
        scheduled_start=payload.scheduled_start,
        scheduled_end=payload.scheduled_end,
        customer_confirmation_status=payload.customer_confirmation_status,
        outcome_notes=payload.outcome_notes,
        enforce_availability=payload.enforce_availability,
        client_ip=_client_ip(request),
    )
    return AppointmentResponse.model_validate(record)


@router.get(
    "/appointments",
    response_model=list[AppointmentResponse],
    dependencies=[APPOINTMENT_READERS],
)
def list_appointments(
    service: AppointmentServiceDep,
    job_id: Annotated[UUID | None, Query()] = None,
    technician_id: Annotated[UUID | None, Query()] = None,
    visit_status: Annotated[VisitStatus | None, Query()] = None,
    customer_confirmation_status: Annotated[CustomerConfirmationStatus | None, Query()] = None,
    scheduled_from: Annotated[datetime | None, Query()] = None,
    scheduled_to: Annotated[datetime | None, Query()] = None,
) -> list[AppointmentResponse]:
    """List scheduled appointments with optional filters (Manager and Front Desk)."""
    records = service.list_appointments(
        job_id=job_id,
        technician_id=technician_id,
        visit_status=visit_status,
        customer_confirmation_status=customer_confirmation_status,
        scheduled_from=scheduled_from,
        scheduled_to=scheduled_to,
    )
    return [AppointmentResponse.model_validate(r) for r in records]


@router.get(
    "/appointments/{appointment_id}",
    response_model=AppointmentResponse,
    dependencies=[APPOINTMENT_READERS],
)
def get_appointment(
    appointment_id: UUID,
    service: AppointmentServiceDep,
) -> AppointmentResponse:
    """Retrieve a single appointment by ID (Manager and Front Desk)."""
    return AppointmentResponse.model_validate(service.get_appointment(appointment_id))


@router.patch(
    "/appointments/{appointment_id}",
    response_model=AppointmentResponse,
)
def update_appointment(
    appointment_id: UUID,
    payload: AppointmentUpdate,
    request: Request,
    actor: JobAssignerDep,
    service: AppointmentServiceDep,
) -> AppointmentResponse:
    """Reschedule, confirm, cancel, or update notes on an appointment (Manager only)."""
    fields = payload.model_fields_set
    record = service.update_appointment(
        actor=actor,
        appointment_id=appointment_id,
        update_technician_id="technician_id" in fields,
        technician_id=payload.technician_id,
        update_scheduled_start="scheduled_start" in fields,
        scheduled_start=payload.scheduled_start,
        update_scheduled_end="scheduled_end" in fields,
        scheduled_end=payload.scheduled_end,
        update_actual_start="actual_start" in fields,
        actual_start=payload.actual_start,
        update_actual_end="actual_end" in fields,
        actual_end=payload.actual_end,
        update_visit_status="visit_status" in fields,
        visit_status=payload.visit_status,
        update_customer_confirmation_status="customer_confirmation_status" in fields,
        customer_confirmation_status=payload.customer_confirmation_status,
        update_outcome_notes="outcome_notes" in fields,
        outcome_notes=payload.outcome_notes,
        enforce_availability=payload.enforce_availability,
        client_ip=_client_ip(request),
    )
    return AppointmentResponse.model_validate(record)


@router.get(
    "/technicians/{technician_id}/appointments",
    response_model=list[AppointmentResponse],
    dependencies=[APPOINTMENT_READERS],
)
def list_technician_appointments(
    technician_id: UUID,
    service: AppointmentServiceDep,
    visit_status: Annotated[VisitStatus | None, Query()] = None,
) -> list[AppointmentResponse]:
    """List appointments for a technician profile (Manager and Front Desk)."""
    records = service.list_technician_appointments(technician_id, visit_status=visit_status)
    return [AppointmentResponse.model_validate(r) for r in records]
