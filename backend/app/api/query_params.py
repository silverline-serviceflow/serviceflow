"""Reusable FastAPI query dependencies for pagination, sorting, and filtering (M3-06 / M3-07)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import Depends, Query

from app.core.exceptions import BadRequestError
from app.schemas.common import SortOrder

DEFAULT_PAGE = 1
# Keeps the offset within PostgreSQL's BIGINT range.
MAX_PAGE = 1_000_000
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
MAX_SEARCH_LENGTH = 100


@dataclass(frozen=True, slots=True)
class PaginationParams:
    """Validated 1-indexed pagination parameters with SQL offset/limit helpers."""

    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


def get_pagination_params(
    page: int = Query(
        default=DEFAULT_PAGE,
        ge=1,
        le=MAX_PAGE,
        description=f"1-indexed page number (1-{MAX_PAGE}).",
    ),
    page_size: int = Query(
        default=DEFAULT_PAGE_SIZE,
        ge=1,
        le=MAX_PAGE_SIZE,
        description=f"Number of records per page (1-{MAX_PAGE_SIZE}).",
    ),
) -> PaginationParams:
    """Parse and validate standard pagination query parameters."""
    return PaginationParams(page=page, page_size=page_size)


PaginationDep = Annotated[PaginationParams, Depends(get_pagination_params)]


@dataclass(frozen=True, slots=True)
class SortParams:
    """Validated sort field and sort direction parameters."""

    sort_by: str
    sort_order: SortOrder


def create_sort_dependency(
    *,
    allowed_fields: Sequence[str],
    default_field: str,
    default_order: SortOrder = SortOrder.DESC,
) -> Callable[..., SortParams]:
    """Create a FastAPI dependency validating sort_by strictly against an allowlist."""
    allowed_tuple = tuple(dict.fromkeys(allowed_fields))
    if not allowed_tuple:
        raise ValueError("allowed_fields must contain at least one sortable field.")
    if default_field not in allowed_tuple:
        raise ValueError(f"default_field {default_field!r} must be in allowed_fields.")

    allowed_set = frozenset(allowed_tuple)
    allowed_display = ", ".join(allowed_tuple)

    def _get_sort_params(
        sort_by: str = Query(
            default=default_field,
            description=f"Sort field. Allowed values: {allowed_display}.",
        ),
        sort_order: SortOrder = Query(
            default=default_order,
            description="Sort direction ('asc' or 'desc').",
        ),
    ) -> SortParams:
        normalized = sort_by.strip()
        if normalized not in allowed_set:
            raise BadRequestError(
                f"Unsupported sort_by field. Allowed fields: {allowed_display}.",
                code="INVALID_SORT_FIELD",
            )
        return SortParams(sort_by=normalized, sort_order=sort_order)

    return _get_sort_params


@dataclass(frozen=True, slots=True)
class DateRangeParams:
    """Validated inclusive calendar date range filter with UTC TIMESTAMPTZ bounds."""

    date_from: date | None = None
    date_to: date | None = None

    def to_utc_bounds(self) -> tuple[datetime | None, datetime | None]:
        """Return (start_inclusive_utc, end_exclusive_utc) for index-friendly range queries."""
        start_utc = (
            datetime.combine(self.date_from, time.min, tzinfo=UTC)
            if self.date_from is not None
            else None
        )
        end_exclusive_utc = (
            datetime.combine(self.date_to + timedelta(days=1), time.min, tzinfo=UTC)
            if self.date_to is not None
            else None
        )
        return start_utc, end_exclusive_utc


def get_date_range_params(
    date_from: date | None = Query(
        default=None,
        description="Inclusive start date (YYYY-MM-DD, UTC).",
    ),
    date_to: date | None = Query(
        default=None,
        description="Inclusive end date (YYYY-MM-DD, UTC).",
    ),
) -> DateRangeParams:
    """Parse and validate optional inclusive start/end date filters."""
    if date_from is not None and date_to is not None and date_from > date_to:
        raise BadRequestError(
            "date_from must be less than or equal to date_to.",
            code="INVALID_DATE_RANGE",
        )
    if date_to == date.max:
        # The exclusive upper bound is the next day, which Python cannot represent.
        raise BadRequestError("date_to is too far in the future.", code="INVALID_DATE_RANGE")
    return DateRangeParams(date_from=date_from, date_to=date_to)


DateRangeDep = Annotated[DateRangeParams, Depends(get_date_range_params)]


def normalize_search_query(
    search: str | None = Query(
        default=None,
        max_length=MAX_SEARCH_LENGTH,
        description="Optional case-insensitive substring search query.",
    ),
) -> str | None:
    """Trim optional search input and reject ASCII control characters."""
    if search is None:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in search):
        raise BadRequestError(
            "Search query must not contain control characters.",
            code="INVALID_FILTER_VALUE",
        )
    cleaned = search.strip()
    return cleaned or None


SearchQueryDep = Annotated[str | None, Depends(normalize_search_query)]
