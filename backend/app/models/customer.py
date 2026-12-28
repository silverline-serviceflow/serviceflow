"""Customer contact record ORM model (M4-01)."""

from sqlalchemy import Sequence

from app.db.base import Base
from app.models import domain

# Created by migration 0002.
customer_code_seq = Sequence("customer_code_seq", metadata=Base.metadata)


class Customer(Base):
    """Staff-recorded customer contact details. Customers never have login credentials."""

    __table__ = domain.customer
