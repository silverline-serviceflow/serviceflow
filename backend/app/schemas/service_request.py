"""Service request schemas."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.service_request import RequestChannel, RequestStatus, ServiceCategory
from app.schemas.fields import BlankToNone, SafeText


class ServiceRequestCreate(BaseModel):
    """Details staff record when a customer asks for service."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    customer_id: UUID
    device_id: UUID | None = Field(
        default=None, description="Omit when the service does not involve a customer's device."
    )
    service_category: ServiceCategory
    request_channel: RequestChannel
    reported_issue: Annotated[SafeText, Field(min_length=1, max_length=4000)]
    service_address: Annotated[Annotated[SafeText, Field(max_length=500)] | None, BlankToNone] = (
        None
    )


class ServiceRequestReview(BaseModel):
    """A manager's review decision. Requests become CONVERTED only by creating a job."""

    model_config = ConfigDict(extra="forbid")

    request_status: Literal[
        RequestStatus.UNDER_REVIEW, RequestStatus.REJECTED, RequestStatus.CANCELLED
    ]


class ServiceRequestStatusResponse(BaseModel):
    """Current status of one service request."""

    model_config = ConfigDict(from_attributes=True)

    request_id: UUID
    request_number: str
    request_status: RequestStatus


class ServiceRequestResponse(ServiceRequestStatusResponse):
    """Service request returned to authorized staff."""

    customer_id: UUID
    device_id: UUID | None
    created_by_user_id: UUID
    service_category: ServiceCategory
    request_channel: RequestChannel
    reported_issue: str
    service_address: str | None
    requested_at: datetime
