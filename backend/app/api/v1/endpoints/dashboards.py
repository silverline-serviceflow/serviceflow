"""Role-specific staff dashboard API endpoints (/api/v1/dashboards/*, mock data initially)."""

from fastapi import APIRouter, status

from app.api.dependencies import (
    DashboardServiceDep,
    FrontDeskDashboardVisibilityDep,
    ManagerDashboardVisibilityDep,
    TechnicianDashboardVisibilityDep,
)
from app.api.query_params import DateRangeDep, PaginationDep
from app.schemas.dashboards import (
    FrontDeskDashboardResponse,
    ManagerDashboardResponse,
    TechnicianDashboardResponse,
)

router = APIRouter(prefix="/dashboards", tags=["Dashboards"])


@router.get(
    "/manager",
    response_model=ManagerDashboardResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Owner / Manager operational dashboard (mock data initially)",
)
def get_manager_dashboard(
    visibility: ManagerDashboardVisibilityDep,
    date_range: DateRangeDep,
    service: DashboardServiceDep,
) -> ManagerDashboardResponse:
    """Return role-scoped Manager operational metrics (MANAGER role only)."""
    return service.get_manager_dashboard(visibility=visibility, date_range=date_range)


@router.get(
    "/technician",
    response_model=TechnicianDashboardResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Technician assigned-work and custody dashboard (mock data initially)",
)
def get_technician_dashboard(
    visibility: TechnicianDashboardVisibilityDep,
    date_range: DateRangeDep,
    pagination: PaginationDep,
    service: DashboardServiceDep,
) -> TechnicianDashboardResponse:
    """Return Technician-scoped assigned jobs, appointments, and custody (TECHNICIAN role only)."""
    return service.get_technician_dashboard(
        visibility=visibility,
        date_range=date_range,
        pagination=pagination,
    )


@router.get(
    "/front-desk",
    response_model=FrontDeskDashboardResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve Front Desk service intake and tracking dashboard (mock data initially)",
)
def get_front_desk_dashboard(
    visibility: FrontDeskDashboardVisibilityDep,
    date_range: DateRangeDep,
    pagination: PaginationDep,
    service: DashboardServiceDep,
) -> FrontDeskDashboardResponse:
    """Return Front Desk intake counters and recent requests (FRONT_DESK role only)."""
    return service.get_front_desk_dashboard(
        visibility=visibility,
        date_range=date_range,
        pagination=pagination,
    )
