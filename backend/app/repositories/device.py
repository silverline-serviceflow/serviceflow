"""Device persistence and lookup queries."""

from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.device import Device
from app.utils.serial import normalize_serial


class DeviceRepository:
    """Parameterized device queries bound to one database session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, device: Device) -> None:
        self._session.add(device)

    def get(self, device_id: UUID) -> Device | None:
        return self._session.get(Device, device_id)

    def search(
        self,
        *,
        customer_id: UUID | None = None,
        query: str | None = None,
        serial_imei: str | None = None,
        offset: int,
        limit: int,
    ) -> tuple[list[Device], int]:
        """Return one page of matching devices, newest first, and the total match count."""
        conditions = []
        if customer_id is not None:
            conditions.append(Device.customer_id == customer_id)
        if serial_imei:
            conditions.append(Device.serial_imei == serial_imei)
        if query:
            conditions.append(
                or_(
                    Device.device_type.icontains(query, autoescape=True),
                    Device.brand.icontains(query, autoescape=True),
                    Device.model.icontains(query, autoescape=True),
                    Device.serial_imei.contains(normalize_serial(query), autoescape=True),
                )
            )

        total = self._session.scalar(select(func.count(Device.device_id)).where(*conditions))
        devices = self._session.scalars(
            select(Device)
            .where(*conditions)
            .order_by(Device.created_at.desc(), Device.device_id)
            .offset(offset)
            .limit(limit)
        )
        return list(devices), total or 0
