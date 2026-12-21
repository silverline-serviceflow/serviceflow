"""Main versioned router for /api/v1/."""

from fastapi import APIRouter

from app.api.dependencies import SettingsDep
from app.schemas.health import ApiInfoResponse

api_router = APIRouter()


@api_router.get("/", response_model=ApiInfoResponse, tags=["Meta"])
def get_api_info(settings: SettingsDep) -> ApiInfoResponse:
    """Return basic API identification metadata."""
    return ApiInfoResponse(
        name=settings.app_name,
        version=settings.app_version,
        api_version="v1",
        status="ok",
        environment=settings.app_env,
    )
