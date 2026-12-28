"""Outstanding custody, parts reconciliation, discrepancy adjustment & closure gate (M6-08)."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import (
    PartsReconciliationServiceDep,
    PartsReconciliationViewerDep,
    SettingsDep,
    StockAdjusterDep,
)
from app.api.query_params import PaginationDep
from app.core.security import resolve_client_ip
from app.schemas.common import PaginatedResponse
from app.schemas.parts_reconciliation import (
    CreateReconciliationAdjustmentRequest,
    IssueItemReconciliationDetailResponse,
    IssueItemReconciliationResponse,
    JobClosureReconciliationResponse,
    ReconciliationAdjustmentResponse,
    TechnicianCustodySummaryResponse,
    UnresolvedPartIssueSummaryResponse,
)

router = APIRouter(prefix="/parts-reconciliation", tags=["Parts Reconciliation"])


@router.get(
    "/items",
    response_model=PaginatedResponse[IssueItemReconciliationResponse],
    status_code=status.HTTP_200_OK,
    summary="List outstanding and reconciled issued part items",
)
def list_reconciliation_items(
    viewer: PartsReconciliationViewerDep,
    service: PartsReconciliationServiceDep,
    pagination: PaginationDep,
    technician_id: UUID | None = Query(
        default=None,
        description="Optional filter by technician ID (Managers may view any technician).",
    ),
    job_id: UUID | None = Query(
        default=None,
        description="Optional filter by service job ID.",
    ),
    part_issue_id: UUID | None = Query(
        default=None,
        description="Optional filter by part issue batch ID.",
    ),
    part_id: UUID | None = Query(
        default=None,
        description="Optional filter by catalogue part ID.",
    ),
    unresolved_only: bool = Query(
        default=False,
        description="When true, return only issue lines with outstanding_quantity > 0.",
    ),
) -> PaginatedResponse[IssueItemReconciliationResponse]:
    """Return derived issued/consumed/returned/adjusted/outstanding totals (role-scoped)."""
    records, total = service.list_reconciliation_items(
        actor=viewer,
        technician_id=technician_id,
        job_id=job_id,
        part_issue_id=part_issue_id,
        part_id=part_id,
        unresolved_only=unresolved_only,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[IssueItemReconciliationResponse.model_validate(r) for r in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get(
    "/items/{issue_item_id}",
    response_model=IssueItemReconciliationDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve full traceable reconciliation detail for an issued part line",
)
def get_reconciliation_item_detail(
    issue_item_id: UUID,
    viewer: PartsReconciliationViewerDep,
    service: PartsReconciliationServiceDep,
) -> IssueItemReconciliationDetailResponse:
    """Return outstanding totals traced to source consumption, return, and adjustment records."""
    detail = service.get_reconciliation_item_detail(
        actor=viewer,
        issue_item_id=issue_item_id,
    )
    return IssueItemReconciliationDetailResponse.model_validate(detail)


@router.get(
    "/technicians/custody",
    response_model=list[TechnicianCustodySummaryResponse],
    status_code=status.HTTP_200_OK,
    summary="Retrieve technician outstanding custody report",
)
def get_technician_custody_report(
    viewer: PartsReconciliationViewerDep,
    service: PartsReconciliationServiceDep,
    technician_id: UUID | None = Query(
        default=None,
        description="Optional filter by technician ID (Managers may view any technician).",
    ),
    unresolved_only: bool = Query(
        default=True,
        description="When true, include only technicians/items with unresolved custody.",
    ),
) -> list[TechnicianCustodySummaryResponse]:
    """Return per-technician outstanding custody totals and item breakdowns (role-scoped)."""
    reports = service.get_technician_custody_report(
        actor=viewer,
        technician_id=technician_id,
        unresolved_only=unresolved_only,
    )
    return [TechnicianCustodySummaryResponse.model_validate(r) for r in reports]


@router.get(
    "/issues/unresolved",
    response_model=PaginatedResponse[UnresolvedPartIssueSummaryResponse],
    status_code=status.HTTP_200_OK,
    summary="List part issue batches with unresolved outstanding custody",
)
def list_unresolved_part_issues(
    viewer: PartsReconciliationViewerDep,
    service: PartsReconciliationServiceDep,
    pagination: PaginationDep,
    technician_id: UUID | None = Query(
        default=None,
        description="Optional filter by technician ID (Managers may view any technician).",
    ),
    job_id: UUID | None = Query(
        default=None,
        description="Optional filter by service job ID.",
    ),
) -> PaginatedResponse[UnresolvedPartIssueSummaryResponse]:
    """Identify part issue batches that still hold unresolved outstanding quantities."""
    records, total = service.list_unresolved_issues(
        actor=viewer,
        technician_id=technician_id,
        job_id=job_id,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[UnresolvedPartIssueSummaryResponse.model_validate(r) for r in records],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.post(
    "/discrepancies",
    response_model=ReconciliationAdjustmentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record Manager-approved discrepancy adjustment for unresolved custody",
)
def create_reconciliation_discrepancy_adjustment(
    payload: CreateReconciliationAdjustmentRequest,
    request: Request,
    settings: SettingsDep,
    manager: StockAdjusterDep,
    service: PartsReconciliationServiceDep,
) -> ReconciliationAdjustmentResponse:
    """Atomically write an auditable loss/damage/adjustment movement (Manager only)."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    created = service.record_discrepancy_adjustment(
        actor=manager,
        issue_item_id=payload.issue_item_id,
        adjustment_quantity=payload.adjustment_quantity,
        discrepancy_type=payload.discrepancy_type,
        reason=payload.reason,
        reference_code=payload.reference_code,
        client_ip=client_ip,
    )
    return ReconciliationAdjustmentResponse.model_validate(created)


@router.get(
    "/jobs/{job_id}/closure-check",
    response_model=JobClosureReconciliationResponse,
    status_code=status.HTTP_200_OK,
    summary="Check whether a service job's parts custody is reconciled for job closure",
)
def check_job_closure_reconciliation(
    job_id: UUID,
    viewer: PartsReconciliationViewerDep,
    service: PartsReconciliationServiceDep,
) -> JobClosureReconciliationResponse:
    """Evaluate mandatory parts reconciliation gate coordinated with M4 job closure."""
    result = service.check_job_closure_reconciliation(
        actor=viewer,
        job_id=job_id,
    )
    return JobClosureReconciliationResponse.model_validate(result)
