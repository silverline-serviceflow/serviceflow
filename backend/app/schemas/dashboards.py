"""Pydantic v2 schemas for role-specific staff dashboard APIs (M3-07, mock data initially)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.common import PaginatedResponse


class DashboardDateRange(BaseModel):
    """Echoed date filter window applied to dashboard metrics."""

    date_from: date | None = None
    date_to: date | None = None


class ManagerJobSummary(BaseModel):
    """Aggregated service-job counters aligned with `vw_open_service_jobs` & `vw_overdue_jobs`."""

    open_jobs: int = Field(..., ge=0)
    overdue_jobs: int = Field(..., ge=0)
    in_progress_jobs: int = Field(..., ge=0)
    completed_jobs_in_range: int = Field(..., ge=0)


class ManagerPendingApprovals(BaseModel):
    """Pending parts approval queue count aligned with `part_request`."""

    pending_part_requests: int = Field(..., ge=0)


class TechnicianWorkloadItem(BaseModel):
    """Active job count per technician aligned with `vw_technician_workload`."""

    technician_name: str
    active_job_count: int = Field(..., ge=0)


class ManagerInventoryAlerts(BaseModel):
    """Inventory summary aligned with `vw_stock_by_location` & `vw_part_issue_reconciliation`."""

    low_stock_parts_count: int = Field(..., ge=0)
    technicians_with_outstanding_custody: int = Field(..., ge=0)


class ManagerPaymentSummary(BaseModel):
    """Service payment totals aligned with `vw_job_payment_summary` (`NUMERIC(12,2)`)."""

    total_collected_amount: Decimal = Field(..., ge=Decimal("0.00"))
    outstanding_balance_amount: Decimal = Field(..., ge=Decimal("0.00"))


class ManagerDashboardResponse(BaseModel):
    """Owner / Manager dashboard response payload (`GET /api/v1/dashboards/manager`)."""

    data_source: Literal["mock"] = "mock"
    generated_at: datetime
    date_range: DashboardDateRange
    job_summary: ManagerJobSummary
    pending_approvals: ManagerPendingApprovals
    technician_workload: list[TechnicianWorkloadItem]
    inventory_alerts: ManagerInventoryAlerts
    payment_summary: ManagerPaymentSummary


class TechnicianAssignedJobItem(BaseModel):
    """Assigned service job summary for the authenticated technician."""

    job_number: str
    job_type: str
    service_mode: Literal["IN_STORE", "ON_SITE"]
    priority: Literal["LOW", "NORMAL", "HIGH", "URGENT"]
    current_status: str
    target_completion_at: datetime | None = None


class TechnicianAppointmentItem(BaseModel):
    """Upcoming scheduled field/service appointment for the authenticated technician."""

    job_number: str
    scheduled_start: datetime
    scheduled_end: datetime
    visit_status: str
    customer_confirmation_status: str


class TechnicianCustodyItem(BaseModel):
    """Outstanding parts custody line aligned with `vw_part_issue_reconciliation`."""

    sku: str
    part_name: str
    job_number: str
    issued_quantity: Decimal = Field(..., gt=Decimal("0"))
    consumed_quantity: Decimal = Field(..., ge=Decimal("0"))
    returned_quantity: Decimal = Field(..., ge=Decimal("0"))
    outstanding_quantity: Decimal = Field(..., ge=Decimal("0"))


class TechnicianDashboardResponse(BaseModel):
    """Technician dashboard response payload (`GET /api/v1/dashboards/technician`)."""

    data_source: Literal["mock"] = "mock"
    generated_at: datetime
    date_range: DashboardDateRange
    technician_user_id: UUID
    assigned_jobs_count: int = Field(..., ge=0)
    upcoming_appointments_count: int = Field(..., ge=0)
    outstanding_custody_items_count: int = Field(..., ge=0)
    assigned_jobs: PaginatedResponse[TechnicianAssignedJobItem]
    upcoming_appointments: list[TechnicianAppointmentItem]
    outstanding_parts_custody: list[TechnicianCustodyItem]


class FrontDeskIntakeSummary(BaseModel):
    """Front Desk operational intake and tracking counters."""

    new_requests_count: int = Field(..., ge=0)
    under_review_requests_count: int = Field(..., ge=0)
    active_jobs_count: int = Field(..., ge=0)
    pending_payments_count: int = Field(..., ge=0)


class FrontDeskRequestItem(BaseModel):
    """Recent internal service request summary for Front Desk intake tracking."""

    request_number: str
    customer_name: str
    service_category: str
    request_channel: Literal["WALK_IN", "PHONE", "OTHER"]
    request_status: str
    requested_at: datetime


class FrontDeskDashboardResponse(BaseModel):
    """Front Desk dashboard response payload (`GET /api/v1/dashboards/front-desk`)."""

    data_source: Literal["mock"] = "mock"
    generated_at: datetime
    date_range: DashboardDateRange
    intake_summary: FrontDeskIntakeSummary
    recent_service_requests: PaginatedResponse[FrontDeskRequestItem]
