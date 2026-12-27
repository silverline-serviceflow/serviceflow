"""Service history schemas."""

from pydantic import BaseModel

from app.schemas.service_job import ServiceJobResponse
from app.schemas.service_request import ServiceRequestResponse


class ServiceHistoryEntry(BaseModel):
    """One service request and the jobs created from it."""

    request: ServiceRequestResponse
    jobs: list[ServiceJobResponse]
