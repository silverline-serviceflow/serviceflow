"""Final cost and handover endpoints (M4-07)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.dependencies import DbSessionDep, require_roles
from app.core.rbac import StaffRole
from app.repositories.staff_users import StaffUserRecord
from app.schemas.job_completion import FinalCostUpdate, HandoverCreate, HandoverResponse
from app.schemas.service_job import ServiceJobResponse
from app.services.job_completion import JobCompletionService

router = APIRouter(prefix="/service-jobs/{job_id}", tags=["Job completion"])


def get_job_completion_service(session: DbSessionDep) -> JobCompletionService:
    """Build the job completion service for the current request."""
    return JobCompletionService(session)


JobCompletionServiceDep = Annotated[JobCompletionService, Depends(get_job_completion_service)]
ManagerDep = Annotated[StaffUserRecord, Depends(require_roles(StaffRole.MANAGER))]
HandoverStaffDep = Annotated[
    StaffUserRecord, Depends(require_roles(StaffRole.MANAGER, StaffRole.FRONT_DESK))
]


@router.put("/final-cost", response_model=ServiceJobResponse)
def set_final_cost(
    job_id: UUID, data: FinalCostUpdate, user: ManagerDep, service: JobCompletionServiceDep
) -> ServiceJobResponse:
    """Set or correct a completed job's final cost. Managers only."""
    return ServiceJobResponse.model_validate(
        service.set_final_cost(job_id, data.final_cost, user.user_id)
    )


@router.post("/handover", response_model=HandoverResponse, status_code=status.HTTP_201_CREATED)
def record_handover(
    job_id: UUID, data: HandoverCreate, user: HandoverStaffDep, service: JobCompletionServiceDep
) -> HandoverResponse:
    """Record who received a completed job."""
    return HandoverResponse.model_validate(service.record_handover(job_id, data, user.user_id))


@router.get("/handover", response_model=HandoverResponse)
def get_handover(
    job_id: UUID, _user: HandoverStaffDep, service: JobCompletionServiceDep
) -> HandoverResponse:
    """Return a job's handover."""
    return HandoverResponse.model_validate(service.get_handover(job_id))
