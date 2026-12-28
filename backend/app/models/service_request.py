"""Service request ORM model (M4-03)."""

from enum import StrEnum

from sqlalchemy import Sequence

from app.db.base import Base
from app.models import domain

# Created by migration 0002.
request_number_seq = Sequence("request_number_seq", metadata=Base.metadata)


class ServiceCategory(StrEnum):
    """Kinds of service Silverline provides."""

    MOBILE_REPAIR = "MOBILE_REPAIR"
    DTV_INSTALLATION = "DTV_INSTALLATION"
    DTV_REPAIR = "DTV_REPAIR"
    FOUR_G_INSTALLATION = "FOUR_G_INSTALLATION"
    FOUR_G_REPAIR = "FOUR_G_REPAIR"
    OTHER = "OTHER"


class RequestChannel(StrEnum):
    """How the customer contacted Silverline."""

    WALK_IN = "WALK_IN"
    PHONE = "PHONE"
    OTHER = "OTHER"


class RequestStatus(StrEnum):
    """Service request lifecycle."""

    NEW = "NEW"
    UNDER_REVIEW = "UNDER_REVIEW"
    CONVERTED = "CONVERTED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


class ServiceRequest(Base):
    """A customer's request for service, recorded by staff."""

    __table__ = domain.service_request
