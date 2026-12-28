"""Technician job assignment endpoints (M5-04 / KAN-286)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, status

from app.api.dependencies import AssignmentServiceDep, JobAssignerDep
from app.repositories.assignments import AssignmentStatus
from app.schemas.assignments import (
    JobAssignmentCreate,
    JobAssignmentReassign,
    JobAssignmentResponse,
    JobAssignmentUpdate,
)

router = APIRouter(tags=["Technician Assignments"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.post(
    "/service-jobs/{job_id}/assignments",
    response_model=JobAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def assign_technician_to_job(
    job_id: UUID,
    payload: JobAssignmentCreate,
    request: Request,
    actor: JobAssignerDep,
    service: AssignmentServiceDep,
) -> JobAssignmentResponse:
    """Assign an ACTIVE technician to an APPROVED or active service job (Manager only)."""
    record = service.assign_technician(
        actor=actor,
        job_id=job_id,
        technician_id=payload.technician_id,
        assignment_role=payload.assignment_role,
        change_note=payload.change_note,
        client_ip=_client_ip(request),
    )
    return JobAssignmentResponse.model_validate(record)


@router.get(
    "/service-jobs/{job_id}/assignments",
    response_model=list[JobAssignmentResponse],
)
def list_job_assignments(
    job_id: UUID,
    _actor: JobAssignerDep,
    service: AssignmentServiceDep,
    assignment_status: Annotated[AssignmentStatus | None, Query()] = None,
) -> list[JobAssignmentResponse]:
    """List assignments for a service job (Manager only)."""
    records = service.list_job_assignments(job_id, assignment_status=assignment_status)
    return [JobAssignmentResponse.model_validate(r) for r in records]


@router.patch(
    "/service-jobs/{job_id}/assignments/{assignment_id}",
    response_model=JobAssignmentResponse,
)
def update_job_assignment(
    job_id: UUID,
    assignment_id: UUID,
    payload: JobAssignmentUpdate,
    request: Request,
    actor: JobAssignerDep,
    service: AssignmentServiceDep,
) -> JobAssignmentResponse:
    """Update role or transition status on an ACTIVE assignment (Manager only)."""
    record = service.update_assignment(
        actor=actor,
        job_id=job_id,
        assignment_id=assignment_id,
        assignment_role=payload.assignment_role,
        assignment_status=payload.assignment_status,
        client_ip=_client_ip(request),
    )
    return JobAssignmentResponse.model_validate(record)


@router.post(
    "/service-jobs/{job_id}/assignments/{assignment_id}/reassign",
    response_model=JobAssignmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def reassign_job_assignment(
    job_id: UUID,
    assignment_id: UUID,
    payload: JobAssignmentReassign,
    request: Request,
    actor: JobAssignerDep,
    service: AssignmentServiceDep,
) -> JobAssignmentResponse:
    """Atomically cancel an ACTIVE assignment and assign another technician (Manager only)."""
    record = service.reassign_assignment(
        actor=actor,
        job_id=job_id,
        assignment_id=assignment_id,
        new_technician_id=payload.new_technician_id,
        assignment_role=payload.assignment_role,
        client_ip=_client_ip(request),
    )
    return JobAssignmentResponse.model_validate(record)


@router.get(
    "/technicians/{technician_id}/assignments",
    response_model=list[JobAssignmentResponse],
)
def list_technician_assignments(
    technician_id: UUID,
    _actor: JobAssignerDep,
    service: AssignmentServiceDep,
    assignment_status: Annotated[AssignmentStatus | None, Query()] = None,
) -> list[JobAssignmentResponse]:
    """List assignments for a technician profile with optional status filter (Manager only)."""
    records = service.list_technician_assignments(
        technician_id,
        assignment_status=assignment_status,
    )
    return [JobAssignmentResponse.model_validate(r) for r in records]
