"""Shared health and API metadata response schemas."""

from typing import Literal

from pydantic import BaseModel


class ApiInfoResponse(BaseModel):
    """Metadata returned by GET /api/v1/."""

    name: str
    version: str
    api_version: str
    status: Literal["ok"]
    environment: str


class HealthLiveResponse(BaseModel):
    """Response returned by GET /health/live."""

    status: Literal["ok"]
    service: str


class HealthReadyResponse(BaseModel):
    """Response returned by GET /health/ready."""

    status: Literal["ready", "degraded"]
    database: Literal["connected", "unavailable"]
    message: str | None = None
