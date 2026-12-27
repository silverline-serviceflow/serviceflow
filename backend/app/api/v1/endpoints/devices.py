"""Staff-only customer device endpoints (M4-02)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import DbSessionDep, require_permissions
from app.api.query_params import PaginationDep, PaginationParams, SearchQueryDep
from app.core.rbac import Permission
from app.models.device import Device
from app.schemas.common import PaginatedResponse
from app.schemas.device import DeviceCreate, DeviceResponse, DeviceUpdate, SerialImei
from app.services.device import DeviceService

router = APIRouter(
    tags=["Devices"],
    dependencies=[Depends(require_permissions(Permission.DEVICES_MANAGE))],
)


def get_device_service(session: DbSessionDep) -> DeviceService:
    """Build the device service for the current request."""
    return DeviceService(session)


DeviceServiceDep = Annotated[DeviceService, Depends(get_device_service)]


def _to_page(
    result: tuple[list[Device], int], pagination: PaginationParams
) -> PaginatedResponse[DeviceResponse]:
    devices, total = result
    return PaginatedResponse.create(
        items=[DeviceResponse.model_validate(device) for device in devices],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post(
    "/customers/{customer_id}/devices",
    response_model=DeviceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_device(
    customer_id: UUID, data: DeviceCreate, service: DeviceServiceDep
) -> DeviceResponse:
    """Record a customer's device. Returns 409 if its serial number or IMEI is already recorded."""
    return DeviceResponse.model_validate(service.create(customer_id, data))


@router.get("/customers/{customer_id}/devices", response_model=PaginatedResponse[DeviceResponse])
def list_customer_devices(
    customer_id: UUID,
    service: DeviceServiceDep,
    pagination: PaginationDep,
) -> PaginatedResponse[DeviceResponse]:
    """List one customer's devices, newest first."""
    result = service.list_for_customer(
        customer_id, page=pagination.page, page_size=pagination.page_size
    )
    return _to_page(result, pagination)


@router.get("/devices", response_model=PaginatedResponse[DeviceResponse])
def list_devices(
    service: DeviceServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    serial_imei: Annotated[
        SerialImei | None, Query(description="Complete serial number or IMEI.")
    ] = None,
) -> PaginatedResponse[DeviceResponse]:
    """Search all devices by type, brand, model or serial number/IMEI."""
    result = service.search(
        query=search, serial_imei=serial_imei, page=pagination.page, page_size=pagination.page_size
    )
    return _to_page(result, pagination)


@router.get("/devices/{device_id}", response_model=DeviceResponse)
def get_device(device_id: UUID, service: DeviceServiceDep) -> DeviceResponse:
    """Return one device."""
    return DeviceResponse.model_validate(service.get(device_id))


@router.patch("/devices/{device_id}", response_model=DeviceResponse)
def update_device(device_id: UUID, data: DeviceUpdate, service: DeviceServiceDep) -> DeviceResponse:
    """Correct a device's details."""
    return DeviceResponse.model_validate(service.update(device_id, data))
