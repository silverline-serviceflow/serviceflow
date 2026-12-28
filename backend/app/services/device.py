"""Device business rules and transaction handling."""

from uuid import UUID

from psycopg.errors import UniqueViolation
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.device import SERIAL_IMEI_CONSTRAINT, Device
from app.repositories.device import DeviceRepository
from app.schemas.device import DeviceCreate, DeviceUpdate
from app.services.customer import CustomerService


class DeviceService:
    """Coordinates staff operations on customer devices."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._devices = DeviceRepository(session)
        self._customers = CustomerService(session)

    def create(self, customer_id: UUID, data: DeviceCreate) -> Device:
        """Record a device for an existing customer."""
        self._customers.get(customer_id)
        device = Device(customer_id=customer_id, **data.model_dump())
        self._devices.add(device)
        self._commit()
        return device

    def get(self, device_id: UUID) -> Device:
        """Return a device or raise a safe not-found error."""
        device = self._devices.get(device_id)
        if device is None:
            raise NotFoundError(
                "Device not found.",
                code="DEVICE_NOT_FOUND",
            )
        return device

    def list_for_customer(
        self, customer_id: UUID, *, page: int, page_size: int
    ) -> tuple[list[Device], int]:
        """List an existing customer's devices."""
        self._customers.get(customer_id)
        return self._devices.search(
            customer_id=customer_id, offset=(page - 1) * page_size, limit=page_size
        )

    def search(
        self, *, query: str | None, serial_imei: str | None, page: int, page_size: int
    ) -> tuple[list[Device], int]:
        """Search all devices by text and/or a complete serial number or IMEI."""
        return self._devices.search(
            query=query, serial_imei=serial_imei, offset=(page - 1) * page_size, limit=page_size
        )

    def update(self, device_id: UUID, data: DeviceUpdate) -> Device:
        """Update only the supplied fields."""
        device = self.get(device_id)
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(device, field, value)
        self._commit()
        return device

    def _commit(self) -> None:
        # The unique constraint decides, so simultaneous requests cannot both succeed.
        try:
            self._session.commit()
        except IntegrityError as error:
            self._session.rollback()
            if (
                isinstance(error.orig, UniqueViolation)
                and error.orig.diag.constraint_name == SERIAL_IMEI_CONSTRAINT
            ):
                raise ConflictError(
                    "A device with this serial number or IMEI is already recorded. "
                    "Search by serial number or IMEI to find it.",
                    code="DEVICE_ALREADY_RECORDED",
                ) from error
            raise
