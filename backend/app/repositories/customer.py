"""Customer persistence and lookup queries."""

from uuid import UUID

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.orm import Session

from app.models.customer import Customer, customer_code_seq
from app.utils.phone import equivalent_phones, normalize_phone

MIN_PHONE_SEARCH_DIGITS = 3


def _has_phone(phones: set[str]) -> ColumnElement[bool]:
    return or_(Customer.phone_primary.in_(phones), Customer.phone_secondary.in_(phones))


def matches_customer(query: str) -> ColumnElement[bool]:
    """Match part of a customer's name, code or phone number."""
    conditions = [
        Customer.full_name.icontains(query, autoescape=True),
        Customer.customer_code.icontains(query, autoescape=True),
    ]
    digits = normalize_phone(query).removeprefix("+")
    if digits.isdecimal() and len(digits) >= MIN_PHONE_SEARCH_DIGITS:
        for phone in equivalent_phones(query):
            conditions.append(Customer.phone_primary.contains(phone, autoescape=True))
            conditions.append(Customer.phone_secondary.contains(phone, autoescape=True))
    return or_(*conditions)


class CustomerRepository:
    """Parameterized customer queries bound to one database session."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def next_code_number(self) -> int:
        """Reserve the next customer code number, safely across concurrent requests."""
        return self._session.scalars(select(customer_code_seq.next_value())).one()

    def add(self, customer: Customer) -> None:
        self._session.add(customer)
        self._session.flush()

    def get(self, customer_id: UUID) -> Customer | None:
        return self._session.get(Customer, customer_id)

    def phone_in_use(self, phones: set[str], exclude_customer_id: UUID | None = None) -> bool:
        """Return whether another customer already has any of these numbers."""
        condition = _has_phone(phones)
        if exclude_customer_id is not None:
            condition = condition & (Customer.customer_id != exclude_customer_id)
        return bool(self._session.scalar(select(exists().where(condition))))

    def search(
        self, *, query: str | None, phone: str | None, offset: int, limit: int
    ) -> tuple[list[Customer], int]:
        """Return one page of matching customers and the total match count."""
        conditions = []
        if query:
            conditions.append(matches_customer(query))
        if phone:
            conditions.append(_has_phone(equivalent_phones(phone)))

        total = self._session.scalar(select(func.count(Customer.customer_id)).where(*conditions))
        customers = self._session.scalars(
            select(Customer)
            .where(*conditions)
            .order_by(func.lower(Customer.full_name), Customer.customer_id)
            .offset(offset)
            .limit(limit)
        )
        return list(customers), total or 0
