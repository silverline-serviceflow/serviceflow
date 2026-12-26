"""Shared Pydantic v2 response envelopes for consistent API contracts (M3-06)."""

import math
from collections.abc import Sequence
from enum import StrEnum
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class SortOrder(StrEnum):
    """Supported sort direction query parameter values."""

    ASC = "asc"
    DESC = "desc"


class MessageResponse(BaseModel):
    """Standard confirmation payload for explicit action endpoints."""

    detail: str


class ErrorResponse(BaseModel):
    """Standard error envelope returned by all non-validation API errors."""

    detail: str
    code: str


class ValidationErrorItem(BaseModel):
    """Sanitized validation error entry (omits raw user input, ctx, and external URLs)."""

    loc: list[str | int]
    msg: str
    type: str


class ValidationErrorResponse(ErrorResponse):
    """Standard HTTP 422 request validation error envelope."""

    errors: list[ValidationErrorItem]


class PaginatedResponse(BaseModel, Generic[T]):
    """Standard paginated collection envelope aligned with coding standards and frontend types."""

    items: list[T]
    total: int = Field(..., ge=0)
    page: int = Field(..., ge=1)
    page_size: int = Field(..., ge=1)
    total_pages: int = Field(..., ge=0)

    @classmethod
    def create(
        cls,
        *,
        items: Sequence[T],
        total: int,
        page: int,
        page_size: int,
    ) -> "PaginatedResponse[T]":
        """Construct a paginated envelope with computed total_pages."""
        total_pages = math.ceil(total / page_size) if total > 0 else 0
        return cls(
            items=list(items),
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
        )
