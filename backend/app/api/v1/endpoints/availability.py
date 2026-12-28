"""Manager-only technician availability endpoints (/api/v1/technicians/{id}/availability)."""

from datetime import date, time
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response, status

from app.api.dependencies import AvailabilityServiceDep, ManagerUserDep, SettingsDep
from app.core.security import resolve_client_ip
from app.schemas.availability import (
    AvailabilityCheckResponse,
    AvailabilityResponse,
    CreateAvailabilityRequest,
    UpdateAvailabilityRequest,
)

router = APIRouter(
    prefix="/technicians/{technician_id}/availability",
    tags=["Technician Availability"],
)


def _client_ip(request: Request, settings: SettingsDep) -> str | None:
    return resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )


@router.post(
    "",
    response_model=AvailabilityResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a regular availability window for a technician",
)
def create_availability(
    technician_id: UUID,
    payload: CreateAvailabilityRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: AvailabilityServiceDep,
) -> AvailabilityResponse:
    record = service.create_availability(
        actor=manager,
        technician_id=technician_id,
        day_of_week=payload.day_of_week,
        start_time=payload.start_time,
        end_time=payload.end_time,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        client_ip=_client_ip(request, settings),
    )
    return AvailabilityResponse.from_record(record)


@router.get(
    "",
    response_model=list[AvailabilityResponse],
    status_code=status.HTTP_200_OK,
    summary="List regular availability windows for a technician",
)
def list_availability(
    technician_id: UUID,
    _manager: ManagerUserDep,
    service: AvailabilityServiceDep,
    day_of_week: int | None = Query(default=None, ge=0, le=6),
    active_on: date | None = Query(
        default=None,
        description="Filter windows whose effective date range includes this date (YYYY-MM-DD).",
    ),
) -> list[AvailabilityResponse]:
    records = service.list_availability(
        technician_id,
        day_of_week=day_of_week,
        active_on=active_on,
    )
    return [AvailabilityResponse.from_record(record) for record in records]


@router.get(
    "/check",
    response_model=AvailabilityCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Check whether a technician is available for a date/time window",
)
def check_availability(
    technician_id: UUID,
    _manager: ManagerUserDep,
    service: AvailabilityServiceDep,
    target_date: date = Query(..., description="Date to check (YYYY-MM-DD)."),
    start_time: time = Query(..., description="Window start time (HH:MM)."),
    end_time: time = Query(..., description="Window end time (HH:MM)."),
) -> AvailabilityCheckResponse:
    is_available, matching = service.check_availability(
        technician_id,
        target_date=target_date,
        start_time=start_time,
        end_time=end_time,
    )
    return AvailabilityCheckResponse(
        technician_id=technician_id,
        target_date=target_date,
        day_of_week=target_date.weekday(),
        start_time=start_time,
        end_time=end_time,
        is_available=is_available,
        matching_windows=[AvailabilityResponse.from_record(record) for record in matching],
    )


@router.get(
    "/{availability_id}",
    response_model=AvailabilityResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve a single availability window",
)
def get_availability(
    technician_id: UUID,
    availability_id: UUID,
    _manager: ManagerUserDep,
    service: AvailabilityServiceDep,
) -> AvailabilityResponse:
    record = service.get_availability(technician_id, availability_id)
    return AvailabilityResponse.from_record(record)


@router.patch(
    "/{availability_id}",
    response_model=AvailabilityResponse,
    status_code=status.HTTP_200_OK,
    summary="Update a technician availability window",
)
def update_availability(
    technician_id: UUID,
    availability_id: UUID,
    payload: UpdateAvailabilityRequest,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: AvailabilityServiceDep,
) -> AvailabilityResponse:
    fields = payload.model_fields_set
    record = service.update_availability(
        actor=manager,
        technician_id=technician_id,
        availability_id=availability_id,
        update_day_of_week="day_of_week" in fields,
        day_of_week=payload.day_of_week,
        update_start_time="start_time" in fields,
        start_time=payload.start_time,
        update_end_time="end_time" in fields,
        end_time=payload.end_time,
        update_effective_from="effective_from" in fields,
        effective_from=payload.effective_from,
        update_effective_to="effective_to" in fields,
        effective_to=payload.effective_to,
        client_ip=_client_ip(request, settings),
    )
    return AvailabilityResponse.from_record(record)


@router.delete(
    "/{availability_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a technician availability window",
)
def delete_availability(
    technician_id: UUID,
    availability_id: UUID,
    request: Request,
    settings: SettingsDep,
    manager: ManagerUserDep,
    service: AvailabilityServiceDep,
) -> Response:
    service.delete_availability(
        actor=manager,
        technician_id=technician_id,
        availability_id=availability_id,
        client_ip=_client_ip(request, settings),
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
