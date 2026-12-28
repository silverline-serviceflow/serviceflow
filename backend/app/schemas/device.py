"""Device request and response schemas."""

from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from app.schemas.fields import BlankToNone, SafeText
from app.utils.serial import normalize_serial


def _validate_serial(value: str) -> str:
    serial = normalize_serial(value)
    if not any(character.isalnum() for character in serial):
        raise PydanticCustomError(
            "invalid_serial_imei", "Serial number or IMEI must contain letters or digits."
        )
    return serial


DeviceType = Annotated[SafeText, Field(min_length=1, max_length=50)]
SerialImei = Annotated[SafeText, Field(max_length=100), AfterValidator(_validate_serial)]
OptionalBrand = Annotated[Annotated[SafeText, Field(max_length=80)] | None, BlankToNone]
OptionalModel = Annotated[Annotated[SafeText, Field(max_length=100)] | None, BlankToNone]
OptionalSerialImei = Annotated[SerialImei | None, BlankToNone]
OptionalNotes = Annotated[Annotated[SafeText, Field(max_length=2000)] | None, BlankToNone]


class DeviceCreate(BaseModel):
    """Details staff record for a customer's device."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    device_type: DeviceType
    brand: OptionalBrand = None
    model: OptionalModel = None
    serial_imei: OptionalSerialImei = None
    notes: OptionalNotes = None


class DeviceUpdate(BaseModel):
    """Partial device update. Omitted fields stay unchanged; null clears optional fields.

    The owner cannot be changed, so past service records stay with the right customer.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    device_type: DeviceType | None = None
    brand: OptionalBrand = None
    model: OptionalModel = None
    serial_imei: OptionalSerialImei = None
    notes: OptionalNotes = None

    @model_validator(mode="after")
    def validate_changes(self) -> Self:
        if not self.model_fields_set:
            raise PydanticCustomError("no_changes", "Provide at least one field to update.")
        if "device_type" in self.model_fields_set and self.device_type is None:
            raise PydanticCustomError("required_field", "device_type cannot be null.")
        return self


class DeviceResponse(BaseModel):
    """Device record returned to authorized staff."""

    model_config = ConfigDict(from_attributes=True)

    device_id: UUID
    customer_id: UUID
    device_type: str
    brand: str | None
    model: str | None
    serial_imei: str | None
    notes: str | None
    created_at: datetime
