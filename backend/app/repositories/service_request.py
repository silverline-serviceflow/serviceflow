"""Service request persistence and lookup queries."""

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.service_request import RequestStatus, ServiceRequest, request_number_seq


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
        customer_id: UUID | None = None,
        status: RequestStatus | None = None,
        request_number: str | None = None,
        offset: int,
        limit: int,
    ) -> tuple[list[ServiceRequest], int]:
        """Return one page of matching requests, newest first, and the total match count."""
        conditions = []
        if customer_id is not None:
            conditions.append(ServiceRequest.customer_id == customer_id)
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
