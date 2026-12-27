"""Staff-only customer contact record endpoints (M4-01)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import DbSessionDep, require_permissions
from app.api.query_params import PaginationDep, SearchQueryDep
from app.core.rbac import Permission
from app.schemas.common import PaginatedResponse
from app.schemas.customer import (
    CustomerCreate,
    CustomerResponse,
    CustomerUpdate,
    Phone,
)
from app.services.customer import CustomerService

router = APIRouter(
    prefix="/customers",
    tags=["Customers"],
    dependencies=[Depends(require_permissions(Permission.CUSTOMERS_MANAGE))],
)


def get_customer_service(session: DbSessionDep) -> CustomerService:
    """Build the customer service for the current request."""
    return CustomerService(session)


CustomerServiceDep = Annotated[CustomerService, Depends(get_customer_service)]


@router.post("", response_model=CustomerResponse, status_code=status.HTTP_201_CREATED)
def create_customer(data: CustomerCreate, service: CustomerServiceDep) -> CustomerResponse:
    """Record a new customer. Returns 409 if a phone number may belong to an existing one."""
    return CustomerResponse.model_validate(service.create(data))


@router.get("", response_model=PaginatedResponse[CustomerResponse])
def list_customers(
    service: CustomerServiceDep,
    pagination: PaginationDep,
    search: SearchQueryDep,
    phone: Annotated[
        Phone | None,
        Query(description="Complete phone number, in local or international format."),
    ] = None,
) -> PaginatedResponse[CustomerResponse]:
    """Search by name, customer code or phone number before recording a new customer."""
    customers, total = service.search(
        query=search, phone=phone, page=pagination.page, page_size=pagination.page_size
    )
    return PaginatedResponse.create(
        items=[CustomerResponse.model_validate(customer) for customer in customers],
        total=total,
        page=pagination.page,
        page_size=pagination.page_size,
    )


@router.get("/{customer_id}", response_model=CustomerResponse)
def get_customer(customer_id: UUID, service: CustomerServiceDep) -> CustomerResponse:
    """Return one customer's contact details."""
    return CustomerResponse.model_validate(service.get(customer_id))


@router.patch("/{customer_id}", response_model=CustomerResponse)
def update_customer(
    customer_id: UUID, data: CustomerUpdate, service: CustomerServiceDep
) -> CustomerResponse:
    """Update a customer's contact details."""
    return CustomerResponse.model_validate(service.update(customer_id, data))
