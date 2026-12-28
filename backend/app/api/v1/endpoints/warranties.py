"""Device and service-job warranty management endpoints (M5-08 / KAN-324)."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status

from app.api.dependencies import WarrantyServiceDep, require_permissions
from app.core.rbac import Permission
from app.repositories.staff_users import StaffUserRecord
from app.repositories.warranties import WarrantyStatus, WarrantyType
from app.schemas.warranties import (
    WarrantyCheckResponse,
    WarrantyCreate,
    WarrantyResponse,
    WarrantyUpdate,
)

router = APIRouter(tags=["Warranties"])

WarrantyManagerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.WARRANTIES_MANAGE)),
]


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post(
    "/warranties",
    response_model=WarrantyResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_warranty(
    payload: WarrantyCreate,
    request: Request,
    actor: WarrantyManagerDep,
    service: WarrantyServiceDep,
) -> WarrantyResponse:
    """Register a warranty linked to a device and/or service job (Manager / Front Desk)."""
    record = service.create_warranty(
        actor=actor,
        device_id=payload.device_id,
        service_job_id=payload.service_job_id,
        warranty_type=payload.warranty_type,
        warranty_start=payload.warranty_start,
        warranty_end=payload.warranty_end,
        terms=payload.terms,
        warranty_status=payload.warranty_status,
        client_ip=_client_ip(request),
    )
    return WarrantyResponse.model_validate(record)


@router.get("/warranties", response_model=list[WarrantyResponse])
def list_warranties(
    _actor: WarrantyManagerDep,
    service: WarrantyServiceDep,
    device_id: Annotated[UUID | None, Query()] = None,
    service_job_id: Annotated[UUID | None, Query()] = None,
    warranty_type: Annotated[WarrantyType | None, Query()] = None,
    warranty_status: Annotated[WarrantyStatus | None, Query()] = None,
    active_on: Annotated[date | None, Query()] = None,
) -> list[WarrantyResponse]:
    """List warranties with optional filters (Manager / Front Desk)."""
    records = service.list_warranties(
        device_id=device_id,
        service_job_id=service_job_id,
        warranty_type=warranty_type,
        warranty_status=warranty_status,
        active_on=active_on,
    )
    return [WarrantyResponse.model_validate(r) for r in records]


@router.get("/warranties/{warranty_id}", response_model=WarrantyResponse)
def get_warranty(
    warranty_id: UUID,
    _actor: WarrantyManagerDep,
    service: WarrantyServiceDep,
) -> WarrantyResponse:
    """Retrieve a single warranty record (Manager / Front Desk)."""
    return WarrantyResponse.model_validate(service.get_warranty(warranty_id))


@router.get("/warranties/{warranty_id}/check", response_model=WarrantyCheckResponse)
def check_warranty(
    warranty_id: UUID,
    _actor: WarrantyManagerDep,
    service: WarrantyServiceDep,
    on_date: Annotated[date | None, Query()] = None,
) -> WarrantyCheckResponse:
    """Check whether a warranty is active and covers `on_date` (defaults to today UTC)."""
    record, checked_on, is_active = service.check_warranty(warranty_id, on_date=on_date)
    return WarrantyCheckResponse(
        warranty_id=record.warranty_id,
        checked_on=checked_on,
        is_active=is_active,
        warranty_status=record.warranty_status,
        warranty_start=record.warranty_start,
        warranty_end=record.warranty_end,
    )


@router.patch("/warranties/{warranty_id}", response_model=WarrantyResponse)
def update_warranty(
    warranty_id: UUID,
    payload: WarrantyUpdate,
    request: Request,
    actor: WarrantyManagerDep,
    service: WarrantyServiceDep,
) -> WarrantyResponse:
    """Update dates, terms, or status on an ACTIVE warranty (Manager / Front Desk)."""
    fields = payload.model_fields_set
    updated = service.update_warranty(
        actor=actor,
        warranty_id=warranty_id,
        update_warranty_start="warranty_start" in fields,
        warranty_start=payload.warranty_start,
        update_warranty_end="warranty_end" in fields,
        warranty_end=payload.warranty_end,
        update_terms="terms" in fields,
        terms=payload.terms,
        update_warranty_status="warranty_status" in fields,
        warranty_status=payload.warranty_status,
        client_ip=_client_ip(request),
    )
    return WarrantyResponse.model_validate(updated)


@router.get("/service-jobs/{job_id}/warranties", response_model=list[WarrantyResponse])
def list_job_warranties(
    job_id: UUID,
    _actor: WarrantyManagerDep,
    service: WarrantyServiceDep,
) -> list[WarrantyResponse]:
    """List all warranties linked to a service job (Manager / Front Desk)."""
    return [WarrantyResponse.model_validate(r) for r in service.list_job_warranties(job_id)]


@router.get("/devices/{device_id}/warranties", response_model=list[WarrantyResponse])
def list_device_warranties(
    device_id: UUID,
    _actor: WarrantyManagerDep,
    service: WarrantyServiceDep,
) -> list[WarrantyResponse]:
    """List all warranties linked to a device (Manager / Front Desk)."""
    return [WarrantyResponse.model_validate(r) for r in service.list_device_warranties(device_id)]
