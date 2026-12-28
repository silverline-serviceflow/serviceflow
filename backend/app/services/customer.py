"""Customer business rules and transaction handling."""

from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.models.customer import Customer
from app.repositories.customer import CustomerRepository
from app.schemas.customer import CustomerCreate, CustomerUpdate
from app.utils.phone import equivalent_phones


class CustomerService:
    """Coordinates staff operations on customer records."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._customers = CustomerRepository(session)

    def create(self, data: CustomerCreate) -> Customer:
        """Create a customer, warning staff first when a phone number is already recorded."""
        if not data.allow_duplicate_phone:
            self._reject_known_phones([data.phone_primary, data.phone_secondary])

        customer = Customer(
            customer_code=f"CUS-{self._customers.next_code_number():06d}",
            **data.model_dump(exclude={"allow_duplicate_phone"}),
        )
        self._customers.add(customer)
        self._session.commit()
        return customer

    def get(self, customer_id: UUID) -> Customer:
        """Return a customer or raise a safe not-found error."""
        customer = self._customers.get(customer_id)
        if customer is None:
            raise NotFoundError(
                "Customer not found.",
                code="CUSTOMER_NOT_FOUND",
            )
        return customer

    def search(
        self, *, query: str | None, phone: str | None, page: int, page_size: int
    ) -> tuple[list[Customer], int]:
        """Search customers by text and/or a complete phone number."""
        return self._customers.search(
            query=query, phone=phone, offset=(page - 1) * page_size, limit=page_size
        )

    def update(self, customer_id: UUID, data: CustomerUpdate) -> Customer:
        """Update only the supplied fields, checking newly entered phone numbers."""
        customer = self.get(customer_id)
        changes = data.model_dump(exclude_unset=True, exclude={"allow_duplicate_phone"})

        if not data.allow_duplicate_phone:
            current = {customer.phone_primary, customer.phone_secondary}
            new_phones = {changes.get("phone_primary"), changes.get("phone_secondary")} - current
            self._reject_known_phones(new_phones, exclude_customer_id=customer_id)

        for field, value in changes.items():
            setattr(customer, field, value)
        if self._session.is_modified(customer):
            customer.updated_at = func.now()
        self._session.commit()
        self._session.refresh(customer)
        return customer

    def _reject_known_phones(
        self, phones: list[str | None] | set[str | None], exclude_customer_id: UUID | None = None
    ) -> None:
        # Families and businesses can share a number, so this is a confirmable warning
        # rather than a database unique constraint.
        candidates = {match for phone in phones if phone for match in equivalent_phones(phone)}
        if candidates and self._customers.phone_in_use(candidates, exclude_customer_id):
            raise ConflictError(
                "A customer with this phone number already exists. Search by phone to select "
                "the existing record, or confirm that this is a different customer.",
                code="POSSIBLE_DUPLICATE_CUSTOMER",
            )
