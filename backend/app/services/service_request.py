"""Service request business rules and transaction handling."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.service_request import RequestStatus, ServiceRequest
from app.repositories.service_request import ServiceRequestRepository
from app.schemas.service_request import ServiceRequestCreate
from app.services.customer import CustomerService
from app.services.device import DeviceService


class ServiceRequestService:
    """Coordinates service request intake and lookup."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._requests = ServiceRequestRepository(session)
        self._customers = CustomerService(session)
        self._devices = DeviceService(session)

    def create(self, data: ServiceRequestCreate, created_by_user_id: UUID) -> ServiceRequest:
        """Record a new request for an existing customer and, optionally, their device."""
        self._customers.get(data.customer_id)
        # A device's owner never changes, so checking here is enough to keep them consistent.
        if data.device_id and self._devices.get(data.device_id).customer_id != data.customer_id:
            raise BusinessRuleError(
                "The selected device belongs to a different customer.",
                code="DEVICE_CUSTOMER_MISMATCH",
            )

        service_request = ServiceRequest(
            request_number=f"REQ-{self._requests.next_request_number():06d}",
            request_status=RequestStatus.NEW,
            created_by_user_id=created_by_user_id,
            **data.model_dump(),
        )
        self._requests.add(service_request)
        self._session.commit()
        return service_request

    def get(self, request_id: UUID) -> ServiceRequest:
        """Return a service request or raise a safe not-found error."""
        service_request = self._requests.get(request_id)
        if service_request is None:
            raise NotFoundError(
                "Service request not found.",
                code="SERVICE_REQUEST_NOT_FOUND",
            )
        return service_request

    def list_for_customer(
        self, customer_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[ServiceRequest], int]:
        """List an existing customer's requests."""
        self._customers.get(customer_id)
        return self._requests.search(
            customer_id=customer_id, offset=(page - 1) * page_size, limit=page_size
        )

    def search(
        self,
        *,
        request_status: RequestStatus | None,
        request_number: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[ServiceRequest], int]:
        """List requests, optionally by status or exact request number."""
        return self._requests.search(
            status=request_status,
            request_number=request_number,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
