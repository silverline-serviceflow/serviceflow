"""Customer request and response schemas."""

from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from app.schemas.fields import BlankToNone, SafeText
from app.utils.phone import is_valid_phone, normalize_phone


def _validate_phone(value: str) -> str:
    phone = normalize_phone(value)
    if not is_valid_phone(phone):
        raise PydanticCustomError(
            "invalid_phone", "Phone number must contain 7 to 15 digits, with an optional leading +."
        )
    return phone


FullName = Annotated[SafeText, Field(min_length=1, max_length=150)]
Phone = Annotated[str, Field(max_length=40), AfterValidator(_validate_phone)]
OptionalPhone = Annotated[Phone | None, BlankToNone]
OptionalEmail = Annotated[
    Annotated[SafeText, Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")] | None,
    BlankToNone,
]
OptionalAddress = Annotated[Annotated[SafeText, Field(max_length=255)] | None, BlankToNone]
OptionalCity = Annotated[Annotated[SafeText, Field(max_length=100)] | None, BlankToNone]

_ALLOW_DUPLICATE = Field(
    default=False,
    description="Set to true only after staff confirm this is not an existing customer.",
)


class CustomerCreate(BaseModel):
    """Details staff record for a new customer."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: FullName
    phone_primary: Phone
    phone_secondary: OptionalPhone = None
    email: OptionalEmail = None
    address_line: OptionalAddress = None
    city: OptionalCity = None
    allow_duplicate_phone: bool = _ALLOW_DUPLICATE


class CustomerUpdate(BaseModel):
    """Partial customer update. Omitted fields stay unchanged; null clears optional fields."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    full_name: FullName | None = None
    phone_primary: Phone | None = None
    phone_secondary: OptionalPhone = None
    email: OptionalEmail = None
    address_line: OptionalAddress = None
    city: OptionalCity = None
    allow_duplicate_phone: bool = _ALLOW_DUPLICATE

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        if not self.model_fields_set - {"allow_duplicate_phone"}:
            raise PydanticCustomError("no_changes", "Provide at least one field to update.")
        for field in ("full_name", "phone_primary"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise PydanticCustomError(
                    "required_field", "{field} cannot be null.", {"field": field}
                )
        return self


class CustomerResponse(BaseModel):
    """Customer contact record returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    customer_id: UUID
    customer_code: str
    full_name: str
    phone_primary: str
    phone_secondary: str | None
    email: str | None
    address_line: str | None
    city: str | None
    created_at: datetime
    updated_at: datetime
