"""Customer and device service history."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.models.service_job import ServiceJob
from app.models.service_request import ServiceRequest
from app.repositories.service_job import ServiceJobRepository
from app.repositories.service_request import ServiceRequestRepository
from app.services.customer import CustomerService
from app.services.device import DeviceService

History = list[tuple[ServiceRequest, list[ServiceJob]]]


class ServiceHistoryService:
    """Looks up past and current services with their jobs."""

    def __init__(self, session: Session) -> None:
        self._requests = ServiceRequestRepository(session)
        self._jobs = ServiceJobRepository(session)
        self._customers = CustomerService(session)
        self._devices = DeviceService(session)

    def for_customer(self, customer_id: UUID, *, page: int, page_size: int) -> tuple[History, int]:
        """Return an existing customer's service history, newest first."""
        self._customers.get(customer_id)
        return self._with_jobs(
            self._requests.search(
                customer_id=customer_id, offset=(page - 1) * page_size, limit=page_size
            )
        )

    def for_device(self, device_id: UUID, *, page: int, page_size: int) -> tuple[History, int]:
        """Return an existing device's service history, newest first."""
        self._devices.get(device_id)
        return self._with_jobs(
            self._requests.search(
                device_id=device_id, offset=(page - 1) * page_size, limit=page_size
            )
        )

    def _with_jobs(self, result: tuple[list[ServiceRequest], int]) -> tuple[History, int]:
        # One query loads the jobs for the whole page.
        requests, total = result
        jobs: dict[UUID, list[ServiceJob]] = {request.request_id: [] for request in requests}
        for job in self._jobs.list_for_requests(list(jobs)):
            jobs[job.request_id].append(job)
        return [(request, jobs[request.request_id]) for request in requests], total
