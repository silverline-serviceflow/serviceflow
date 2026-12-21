"""Process liveness and PostgreSQL readiness health endpoints."""

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.api.dependencies import SettingsDep
from app.db.session import check_database_connectivity
from app.schemas.health import HealthLiveResponse, HealthReadyResponse

router = APIRouter(tags=["Health"])


@router.get("/health/live", response_model=HealthLiveResponse)
def health_live(settings: SettingsDep) -> HealthLiveResponse:
    """Confirm the FastAPI process is running without querying the database."""
    return HealthLiveResponse(status="ok", service=settings.app_name)


@router.get(
    "/health/ready",
    response_model=HealthReadyResponse,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": HealthReadyResponse,
            "description": "Database is currently unavailable.",
        }
    },
)
def health_ready() -> JSONResponse:
    """Verify PostgreSQL connectivity using a lightweight SELECT 1 probe."""
    is_connected = check_database_connectivity()
    if is_connected:
        payload = HealthReadyResponse(status="ready", database="connected")
        return JSONResponse(
            status_code=status.HTTP_200_OK,
            content=payload.model_dump(exclude_none=True),
        )

    payload = HealthReadyResponse(
        status="degraded",
        database="unavailable",
        message="Database connectivity check failed.",
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(exclude_none=True),
    )
