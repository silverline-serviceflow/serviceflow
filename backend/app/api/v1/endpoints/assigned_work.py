"""Technician self-scoped assigned work and field visit outcome endpoints (M5-06 / KAN-288)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from app.api.dependencies import AssignedWorkServiceDep, require_permissions
from app.core.rbac import Permission
from app.models.service_job import JobStatus
from app.repositories.assignments import AssignmentStatus
from app.repositories.staff_users import StaffUserRecord
from app.schemas.assigned_work import (
    AssignedJobResponse,
    TechnicianVisitResponse,
    VisitOutcomeRequest,
)

router = APIRouter(tags=["Technician Assigned Work"])

AssignedWorkViewerDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.ASSIGNED_WORK_VIEW)),
]
VisitOutcomeRecorderDep = Annotated[
    StaffUserRecord,
    Depends(require_permissions(Permission.VISIT_OUTCOME_RECORD)),
]


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get(
    "/me/assigned-jobs",
    response_model=list[AssignedJobResponse],
)
def list_my_assigned_jobs(
    actor: AssignedWorkViewerDep,
    service: AssignedWorkServiceDep,
    assignment_status: Annotated[AssignmentStatus | None, Query()] = AssignmentStatus.ACTIVE,
    job_status: Annotated[JobStatus | None, Query()] = None,
) -> list[AssignedJobResponse]:
    """List jobs assigned to the authenticated technician (defaults to ACTIVE)."""
    items = service.list_my_jobs(
        actor,
        assignment_status=assignment_status,
        job_status=job_status,
    )
    return [AssignedJobResponse.model_validate(item) for item in items]


@router.get(
    "/me/appointments",
    response_model=list[TechnicianVisitResponse],
)
def list_my_appointments(
    actor: AssignedWorkViewerDep,
    service: AssignedWorkServiceDep,
    visit_status: Annotated[str | None, Query()] = None,
) -> list[TechnicianVisitResponse]:
    """List field-service appointments assigned to the authenticated technician."""
    items = service.list_my_appointments(actor, visit_status=visit_status)
    return [TechnicianVisitResponse.model_validate(item) for item in items]


@router.post(
    "/appointments/{appointment_id}/outcome",
    response_model=TechnicianVisitResponse,
)
def record_visit_outcome(
    appointment_id: UUID,
    payload: VisitOutcomeRequest,
    request: Request,
    actor: VisitOutcomeRecorderDep,
    service: AssignedWorkServiceDep,
) -> TechnicianVisitResponse:
    """Record actual start/end times, outcome status, and notes for own visit."""
    updated = service.record_visit_outcome(
        actor=actor,
        appointment_id=appointment_id,
        visit_status=payload.visit_status,
        actual_start=payload.actual_start,
        actual_end=payload.actual_end,
        outcome_notes=payload.outcome_notes,
        client_ip=_client_ip(request),
    )
    return TechnicianVisitResponse.model_validate(updated)
