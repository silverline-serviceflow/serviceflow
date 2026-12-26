"""Role-scoped dashboard service with mock data provider (M3-07).

Uses a `DashboardDataProvider` protocol so `MockDashboardDataProvider` can be replaced with
PostgreSQL view queries (`M1-09`) once `M4`, `M5`, and `M6` tables and views are implemented.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Protocol
from uuid import UUID

from app.api.query_params import DateRangeParams, PaginationParams
from app.core.exceptions import ForbiddenError
from app.core.reporting import DashboardScope, VisibilityContext
from app.schemas.common import PaginatedResponse
from app.schemas.dashboards import (
    DashboardDateRange,
    FrontDeskDashboardResponse,
    FrontDeskIntakeSummary,
    FrontDeskRequestItem,
    ManagerDashboardResponse,
    ManagerInventoryAlerts,
    ManagerJobSummary,
    ManagerPaymentSummary,
    ManagerPendingApprovals,
    TechnicianAppointmentItem,
    TechnicianAssignedJobItem,
    TechnicianCustodyItem,
    TechnicianDashboardResponse,
    TechnicianWorkloadItem,
)


class DashboardDataProvider(Protocol):
    """Swappable data provider contract for role-specific dashboards."""

    def load_manager_dashboard(self, *, date_range: DateRangeParams) -> ManagerDashboardResponse:
        """Build the Owner / Manager operational summary."""

    def load_technician_dashboard(
        self,
        *,
        technician_user_id: UUID,
        date_range: DateRangeParams,
        pagination: PaginationParams,
    ) -> TechnicianDashboardResponse:
        """Build the Technician-scoped assigned work and custody summary."""

    def load_front_desk_dashboard(
        self,
        *,
        date_range: DateRangeParams,
        pagination: PaginationParams,
    ) -> FrontDeskDashboardResponse:
        """Build the Front Desk service intake and tracking summary."""


def _in_date_range(timestamp: datetime, date_range: DateRangeParams) -> bool:
    start_utc, end_exclusive_utc = date_range.to_utc_bounds()
    ts_utc = timestamp.astimezone(UTC)
    if start_utc is not None and ts_utc < start_utc:
        return False
    if end_exclusive_utc is not None and ts_utc >= end_exclusive_utc:
        return False
    return True


class MockDashboardDataProvider:
    """Synthetic mock data provider authorized by Team Lead for initial M2/M3 integration."""

    def load_manager_dashboard(self, *, date_range: DateRangeParams) -> ManagerDashboardResponse:
        now = datetime.now(UTC)
        return ManagerDashboardResponse(
            data_source="mock",
            generated_at=now,
            date_range=DashboardDateRange(
                date_from=date_range.date_from,
                date_to=date_range.date_to,
            ),
            job_summary=ManagerJobSummary(
                open_jobs=14,
                overdue_jobs=2,
                in_progress_jobs=8,
                completed_jobs_in_range=19,
            ),
            pending_approvals=ManagerPendingApprovals(pending_part_requests=3),
            technician_workload=[
                TechnicianWorkloadItem(
                    technician_name="Synthetic Tech A (Mobile)", active_job_count=4
                ),
                TechnicianWorkloadItem(
                    technician_name="Synthetic Tech B (DTV/4G)", active_job_count=3
                ),
                TechnicianWorkloadItem(
                    technician_name="Synthetic Tech C (Field)", active_job_count=1
                ),
            ],
            inventory_alerts=ManagerInventoryAlerts(
                low_stock_parts_count=2,
                technicians_with_outstanding_custody=3,
            ),
            payment_summary=ManagerPaymentSummary(
                total_collected_amount=Decimal("148500.00"),
                outstanding_balance_amount=Decimal("26750.00"),
            ),
        )

    def load_technician_dashboard(
        self,
        *,
        technician_user_id: UUID,
        date_range: DateRangeParams,
        pagination: PaginationParams,
    ) -> TechnicianDashboardResponse:
        now = datetime.now(UTC)
        all_jobs = [
            TechnicianAssignedJobItem(
                job_number="JOB-2026-0101",
                job_type="MOBILE_REPAIR",
                service_mode="IN_STORE",
                priority="HIGH",
                current_status="IN_PROGRESS",
                target_completion_at=now + timedelta(hours=6),
            ),
            TechnicianAssignedJobItem(
                job_number="JOB-2026-0104",
                job_type="DTV_INSTALLATION",
                service_mode="ON_SITE",
                priority="NORMAL",
                current_status="ASSIGNED",
                target_completion_at=now + timedelta(days=1),
            ),
            TechnicianAssignedJobItem(
                job_number="JOB-2026-0108",
                job_type="FOUR_G_REPAIR",
                service_mode="ON_SITE",
                priority="URGENT",
                current_status="IN_PROGRESS",
                target_completion_at=now + timedelta(hours=3),
            ),
        ]
        filtered_jobs = [
            job
            for job in all_jobs
            if job.target_completion_at is None
            or _in_date_range(job.target_completion_at, date_range)
        ]
        paged_jobs = filtered_jobs[pagination.offset : pagination.offset + pagination.limit]

        appointments = [
            TechnicianAppointmentItem(
                job_number="JOB-2026-0104",
                scheduled_start=now + timedelta(hours=4),
                scheduled_end=now + timedelta(hours=6),
                visit_status="CONFIRMED",
                customer_confirmation_status="CONFIRMED",
            ),
            TechnicianAppointmentItem(
                job_number="JOB-2026-0108",
                scheduled_start=now + timedelta(days=1, hours=2),
                scheduled_end=now + timedelta(days=1, hours=4),
                visit_status="SCHEDULED",
                customer_confirmation_status="PENDING",
            ),
        ]
        filtered_appointments = [
            appt for appt in appointments if _in_date_range(appt.scheduled_start, date_range)
        ]

        custody_items = [
            TechnicianCustodyItem(
                sku="MOCK-LCD-A54",
                part_name="Synthetic Display Assembly",
                job_number="JOB-2026-0101",
                issued_quantity=Decimal("2.000"),
                consumed_quantity=Decimal("1.000"),
                returned_quantity=Decimal("0.000"),
                outstanding_quantity=Decimal("1.000"),
            ),
            TechnicianCustodyItem(
                sku="MOCK-COAX-RG6",
                part_name="Synthetic RG6 Coaxial Cable (Meters)",
                job_number="JOB-2026-0104",
                issued_quantity=Decimal("25.000"),
                consumed_quantity=Decimal("15.000"),
                returned_quantity=Decimal("0.000"),
                outstanding_quantity=Decimal("10.000"),
            ),
        ]

        return TechnicianDashboardResponse(
            data_source="mock",
            generated_at=now,
            date_range=DashboardDateRange(
                date_from=date_range.date_from,
                date_to=date_range.date_to,
            ),
            technician_user_id=technician_user_id,
            assigned_jobs_count=len(filtered_jobs),
            upcoming_appointments_count=len(filtered_appointments),
            outstanding_custody_items_count=len(custody_items),
            assigned_jobs=PaginatedResponse.create(
                items=paged_jobs,
                total=len(filtered_jobs),
                page=pagination.page,
                page_size=pagination.page_size,
            ),
            upcoming_appointments=filtered_appointments,
            outstanding_parts_custody=custody_items,
        )

    def load_front_desk_dashboard(
        self,
        *,
        date_range: DateRangeParams,
        pagination: PaginationParams,
    ) -> FrontDeskDashboardResponse:
        now = datetime.now(UTC)
        all_requests = [
            FrontDeskRequestItem(
                request_number="REQ-2026-0201",
                customer_name="Synthetic Customer A",
                service_category="MOBILE_REPAIR",
                request_channel="WALK_IN",
                request_status="NEW",
                requested_at=now - timedelta(hours=1),
            ),
            FrontDeskRequestItem(
                request_number="REQ-2026-0202",
                customer_name="Synthetic Customer B",
                service_category="DTV_INSTALLATION",
                request_channel="PHONE",
                request_status="UNDER_REVIEW",
                requested_at=now - timedelta(hours=3),
            ),
            FrontDeskRequestItem(
                request_number="REQ-2026-0203",
                customer_name="Synthetic Customer C",
                service_category="FOUR_G_REPAIR",
                request_channel="WALK_IN",
                request_status="CONVERTED",
                requested_at=now - timedelta(hours=5),
            ),
        ]
        filtered = [req for req in all_requests if _in_date_range(req.requested_at, date_range)]
        paged = filtered[pagination.offset : pagination.offset + pagination.limit]

        return FrontDeskDashboardResponse(
            data_source="mock",
            generated_at=now,
            date_range=DashboardDateRange(
                date_from=date_range.date_from,
                date_to=date_range.date_to,
            ),
            intake_summary=FrontDeskIntakeSummary(
                new_requests_count=sum(1 for r in filtered if r.request_status == "NEW"),
                under_review_requests_count=sum(
                    1 for r in filtered if r.request_status == "UNDER_REVIEW"
                ),
                active_jobs_count=14,
                pending_payments_count=4,
            ),
            recent_service_requests=PaginatedResponse.create(
                items=paged,
                total=len(filtered),
                page=pagination.page,
                page_size=pagination.page_size,
            ),
        )


class DashboardService:
    """Enforces dashboard visibility boundaries before delegating to the data provider."""

    def __init__(self, provider: DashboardDataProvider) -> None:
        self._provider = provider

    def get_manager_dashboard(
        self,
        *,
        visibility: VisibilityContext,
        date_range: DateRangeParams,
    ) -> ManagerDashboardResponse:
        if visibility.scope is not DashboardScope.MANAGER:
            raise ForbiddenError(
                "Manager dashboard scope required.",
                code="DASHBOARD_SCOPE_FORBIDDEN",
            )
        return self._provider.load_manager_dashboard(date_range=date_range)

    def get_technician_dashboard(
        self,
        *,
        visibility: VisibilityContext,
        date_range: DateRangeParams,
        pagination: PaginationParams,
    ) -> TechnicianDashboardResponse:
        if (
            visibility.scope is not DashboardScope.TECHNICIAN
            or visibility.restricted_to_user_id is None
        ):
            raise ForbiddenError(
                "Technician dashboard scope required.",
                code="DASHBOARD_SCOPE_FORBIDDEN",
            )
        return self._provider.load_technician_dashboard(
            technician_user_id=visibility.restricted_to_user_id,
            date_range=date_range,
            pagination=pagination,
        )

    def get_front_desk_dashboard(
        self,
        *,
        visibility: VisibilityContext,
        date_range: DateRangeParams,
        pagination: PaginationParams,
    ) -> FrontDeskDashboardResponse:
        if visibility.scope is not DashboardScope.FRONT_DESK:
            raise ForbiddenError(
                "Front Desk dashboard scope required.",
                code="DASHBOARD_SCOPE_FORBIDDEN",
            )
        return self._provider.load_front_desk_dashboard(
            date_range=date_range,
            pagination=pagination,
        )
