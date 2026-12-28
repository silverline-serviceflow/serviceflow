"""Service request persistence and lookup queries."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.device import Device
from app.models.service_request import (
    RequestStatus,
    ServiceCategory,
    ServiceRequest,
    request_number_seq,
)
from app.repositories.customer import matches_customer
from app.utils.serial import normalize_serial


def matches_request(query: str) -> ColumnElement[bool]:
    """Match part of a request number, its customer's details or its device's serial/IMEI."""
    customers = select(Customer.customer_id).where(matches_customer(query))
    devices = select(Device.device_id).where(
        Device.serial_imei.contains(normalize_serial(query), autoescape=True)
    )
    return or_(
        ServiceRequest.request_number.icontains(query, autoescape=True),
        ServiceRequest.customer_id.in_(customers),
        ServiceRequest.device_id.in_(devices),
    )


class ServiceRequestRepository:
    """Parameterized service request queries bound to one database session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def next_request_number(self) -> int:
        """Reserve the next request number, safely across concurrent requests."""
        return self._session.scalars(select(request_number_seq.next_value())).one()

    def add(self, service_request: ServiceRequest) -> None:
        self._session.add(service_request)

    def get(self, request_id: UUID) -> ServiceRequest | None:
        return self._session.get(ServiceRequest, request_id)

    def get_for_update(self, request_id: UUID) -> ServiceRequest | None:
        """Load the latest row and lock it until the transaction ends."""
        return self._session.get(
            ServiceRequest, request_id, with_for_update=True, populate_existing=True
        )

    def search(
        self,
        *,
        query: str | None = None,
        customer_id: UUID | None = None,
        device_id: UUID | None = None,
        category: ServiceCategory | None = None,
        requested_from: datetime | None = None,
        requested_before: datetime | None = None,
        status: RequestStatus | None = None,
        request_number: str | None = None,
        offset: int,
        limit: int,
    ) -> tuple[list[ServiceRequest], int]:
        """Return one page of matching requests, newest first, and the total match count."""
        conditions = []
        if query:
            conditions.append(matches_request(query))
        if customer_id is not None:
            conditions.append(ServiceRequest.customer_id == customer_id)
        if device_id is not None:
            conditions.append(ServiceRequest.device_id == device_id)
        if category is not None:
            conditions.append(ServiceRequest.service_category == category)
        if requested_from is not None:
            conditions.append(ServiceRequest.requested_at >= requested_from)
        if requested_before is not None:
            conditions.append(ServiceRequest.requested_at < requested_before)
        if status is not None:
            conditions.append(ServiceRequest.request_status == status)
        if request_number:
            conditions.append(ServiceRequest.request_number == request_number)

        total = self._session.scalar(
            select(func.count(ServiceRequest.request_id)).where(*conditions)
        )
        requests = self._session.scalars(
            select(ServiceRequest)
            .where(*conditions)
            .order_by(ServiceRequest.requested_at.desc(), ServiceRequest.request_id)
            .offset(offset)
            .limit(limit)
        )
        return list(requests), total or 0
