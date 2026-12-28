"""Technician diagnosis and work-performed endpoints (M4-05)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.dependencies import DbSessionDep, DiagnosisRecorderDep, require_permissions
from app.api.query_params import PaginationDep
from app.core.rbac import Permission, StaffRole
from app.repositories.staff_users import StaffUserRecord
from app.schemas.common import PaginatedResponse
from app.schemas.diagnosis import DiagnosisCreate, DiagnosisResponse
from app.services.diagnosis import DiagnosisService

router = APIRouter(prefix="/service-jobs/{job_id}/diagnosis", tags=["Diagnosis"])


def get_diagnosis_service(session: DbSessionDep) -> DiagnosisService:
    """Build the diagnosis service for the current request."""
    return DiagnosisService(session)


DiagnosisServiceDep = Annotated[DiagnosisService, Depends(get_diagnosis_service)]
DiagnosisViewerDep = Annotated[
    StaffUserRecord, Depends(require_permissions(Permission.DIAGNOSIS_VIEW))
]


@router.post("", response_model=DiagnosisResponse, status_code=status.HTTP_201_CREATED)
def create_diagnosis(
    job_id: UUID, data: DiagnosisCreate, user: DiagnosisRecorderDep, service: DiagnosisServiceDep
) -> DiagnosisResponse:
    """Record findings and work performed. Only for technicians assigned to the job."""
    return DiagnosisResponse.model_validate(service.create(job_id, data, user.user_id))


@router.get("", response_model=PaginatedResponse[DiagnosisResponse])
def list_diagnoses(
    job_id: UUID,
    user: DiagnosisViewerDep,
    service: DiagnosisServiceDep,
    pagination: PaginationDep,
) -> PaginatedResponse[DiagnosisResponse]:
    """List a job's diagnoses, newest first. Technicians only see jobs assigned to them."""
    diagnoses, total = service.list_for_job(
        job_id,
        user.user_id,
        assigned_only=StaffRole.MANAGER not in user.roles,
        page=pagination.page,
        page_size=pagination.page_size,
    )
    return PaginatedResponse.create(
        items=[DiagnosisResponse.model_validate(diagnosis) for diagnosis in diagnoses],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )
