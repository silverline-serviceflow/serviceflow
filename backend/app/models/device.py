"""Customer device ORM model (M4-02)."""

from app.db.base import Base
from app.models import domain

SERIAL_IMEI_CONSTRAINT = "uq_device_serial_imei"


class Device(Base):
    """A customer's device. Service types that involve no device simply have no record here."""

    __table__ = domain.device
