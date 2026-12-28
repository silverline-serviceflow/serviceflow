"""Main versioned router for /api/v1/."""

from fastapi import APIRouter, Depends

from app.api.dependencies import SettingsDep
from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.customers import router as customers_router
from app.api.v1.endpoints.dashboards import router as dashboards_router
from app.api.v1.endpoints.inventory_reports import (
    inventory_reports_router,
    stock_movements_router,
)
from app.api.v1.endpoints.part_consumptions import router as part_consumptions_router
from app.api.v1.endpoints.part_issues import router as part_issues_router
from app.api.v1.endpoints.part_requests import router as part_requests_router
from app.api.v1.endpoints.part_returns import router as part_returns_router
from app.api.v1.endpoints.parts import router as parts_router
from app.api.v1.endpoints.parts_reconciliation import (
    router as parts_reconciliation_router,
)
from app.api.v1.endpoints.stock_balances import (
    adjustments_router as stock_adjustments_router,
)
from app.api.v1.endpoints.stock_balances import (
    balances_router as stock_balances_router,
)
from app.api.v1.endpoints.stock_locations import router as stock_locations_router
from app.api.v1.endpoints.users import router as users_router
from app.core.versioning import attach_api_version_header
from app.schemas.health import ApiInfoResponse

api_router = APIRouter(dependencies=[Depends(attach_api_version_header)])
api_router.include_router(auth_router)
api_router.include_router(users_router)
api_router.include_router(customers_router)
api_router.include_router(dashboards_router)
api_router.include_router(parts_router)
api_router.include_router(part_requests_router)
api_router.include_router(part_issues_router)
api_router.include_router(part_consumptions_router)
api_router.include_router(part_returns_router)
api_router.include_router(parts_reconciliation_router)
api_router.include_router(stock_locations_router)
api_router.include_router(stock_balances_router)
api_router.include_router(stock_adjustments_router)
api_router.include_router(stock_movements_router)
api_router.include_router(inventory_reports_router)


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
