"""Reusable validated field types for request schemas."""

from typing import Annotated

from pydantic import AfterValidator, BeforeValidator
from pydantic_core import PydanticCustomError


def _reject_null_character(value: str) -> str:
    # PostgreSQL text cannot store NUL, so reject it here instead of failing in the database.
    if "\x00" in value:
        raise PydanticCustomError("invalid_text", "Text contains an unsupported character.")
    return value


def _blank_to_none(value: object) -> object:
    return None if isinstance(value, str) and not value.strip() else value


SafeText = Annotated[str, AfterValidator(_reject_null_character)]
BlankToNone = BeforeValidator(_blank_to_none)
