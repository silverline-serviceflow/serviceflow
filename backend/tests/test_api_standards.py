"""Comprehensive tests for M3-06 API Response, Pagination, Filtering, and Versioning Standards."""

from datetime import UTC, date, datetime

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.query_params import (
    DateRangeDep,
    DateRangeParams,
    PaginationDep,
    SearchQueryDep,
    SortParams,
    create_sort_dependency,
)
from app.core.config import Settings
from app.core.exceptions import BusinessRuleError
from app.core.versioning import (
    API_VERSION_HEADER,
    CURRENT_API_VERSION,
    DEPRECATION_HEADER,
    SUNSET_HEADER,
    deprecated_route,
)
from app.main import create_application
from app.schemas.common import MessageResponse, PaginatedResponse, SortOrder


def _build_standards_test_app(test_settings: Settings) -> FastAPI:
    app = create_application(settings=test_settings)
    sort_dep = create_sort_dependency(
        allowed_fields=("created_at", "username", "email"),
        default_field="created_at",
        default_order=SortOrder.DESC,
    )

    @app.get("/api/v1/probe/items", response_model=PaginatedResponse[dict[str, object]])
    def probe_items(
        pagination: PaginationDep,
        date_range: DateRangeDep,
        search: SearchQueryDep,
        sort: SortParams = Depends(sort_dep),
    ) -> PaginatedResponse[dict[str, object]]:
        start_utc, end_exclusive_utc = date_range.to_utc_bounds()
        return PaginatedResponse.create(
            items=[
                {
                    "offset": pagination.offset,
                    "limit": pagination.limit,
                    "sort_by": sort.sort_by,
                    "sort_order": sort.sort_order.value,
                    "search": search,
                    "start_utc": start_utc.isoformat() if start_utc else None,
                    "end_exclusive_utc": (
                        end_exclusive_utc.isoformat() if end_exclusive_utc else None
                    ),
                }
            ],
            total=45,
            page=pagination.page,
            page_size=pagination.page_size,
        )

    @app.get("/api/v1/probe/business-rule")
    def probe_business_rule() -> None:
        raise BusinessRuleError(
            "Cannot close job while parts custody is unresolved.",
            code="OUTSTANDING_PARTS_CUSTODY",
        )

    @app.get(
        "/api/v1/probe/legacy",
        response_model=MessageResponse,
        dependencies=[
            Depends(
                deprecated_route(
                    sunset_http_date="Wed, 30 Jun 2027 23:59:59 GMT",
                    successor_path="/api/v2/probe/modern",
                )
            )
        ],
    )
    def probe_legacy() -> MessageResponse:
        return MessageResponse(detail="Legacy response still supported during sunset window.")

    return app


# ---------------------------------------------------------------------------
# KAN-186 & KAN-188: PaginatedResponse & PaginationParams
# ---------------------------------------------------------------------------
def test_paginated_response_computes_total_pages() -> None:
    empty = PaginatedResponse[str].create(items=[], total=0, page=1, page_size=20)
    assert empty.model_dump() == {
        "items": [],
        "total": 0,
        "page": 1,
        "page_size": 20,
        "total_pages": 0,
    }

    exact = PaginatedResponse[int].create(items=[1, 2], total=40, page=1, page_size=20)
    assert exact.total_pages == 2

    partial = PaginatedResponse[int].create(items=[1], total=41, page=3, page_size=20)
    assert partial.total_pages == 3


def test_pagination_sorting_and_filtering_defaults_and_custom_values(
    test_settings: Settings,
) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        default_resp = client.get("/api/v1/probe/items")
        assert default_resp.status_code == 200
        body = default_resp.json()
        assert body["total"] == 45
        assert body["page"] == 1
        assert body["page_size"] == 20
        assert body["total_pages"] == 3
        assert body["items"][0] == {
            "offset": 0,
            "limit": 20,
            "sort_by": "created_at",
            "sort_order": "desc",
            "search": None,
            "start_utc": None,
            "end_exclusive_utc": None,
        }

        custom_resp = client.get(
            "/api/v1/probe/items",
            params={
                "page": 2,
                "page_size": 10,
                "sort_by": "username",
                "sort_order": "asc",
                "search": "  silva  ",
                "date_from": "2026-12-01",
                "date_to": "2026-12-26",
            },
        )
        assert custom_resp.status_code == 200
        item = custom_resp.json()["items"][0]
        assert item["offset"] == 10
        assert item["limit"] == 10
        assert item["sort_by"] == "username"
        assert item["sort_order"] == "asc"
        assert item["search"] == "silva"
        assert item["start_utc"] == "2026-12-01T00:00:00+00:00"
        assert item["end_exclusive_utc"] == "2026-12-27T00:00:00+00:00"


@pytest.mark.parametrize(
    "params",
    [
        {"page": 0},
        {"page": -1},
        {"page": 1_000_001},
        {"page_size": 0},
        {"page_size": 101},
        {"sort_order": "sideways"},
    ],
)
def test_invalid_pagination_or_sort_order_returns_sanitized_422(
    test_settings: Settings,
    params: dict[str, object],
) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        resp = client.get("/api/v1/probe/items", params=params)
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"


def test_disallowed_sort_field_returns_400(test_settings: Settings) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        resp = client.get("/api/v1/probe/items", params={"sort_by": "password_hash; DROP TABLE"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "INVALID_SORT_FIELD"
    assert "DROP TABLE" not in resp.text


def test_create_sort_dependency_validates_configuration() -> None:
    with pytest.raises(ValueError, match="at least one"):
        create_sort_dependency(allowed_fields=(), default_field="id")
    with pytest.raises(ValueError, match="must be in allowed_fields"):
        create_sort_dependency(allowed_fields=("created_at",), default_field="missing")


# ---------------------------------------------------------------------------
# KAN-189: Date range & search filtering conventions
# ---------------------------------------------------------------------------
def test_date_range_rejects_last_representable_date(test_settings: Settings) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        rejected = client.get("/api/v1/probe/items", params={"date_to": "9999-12-31"})
        accepted = client.get("/api/v1/probe/items", params={"date_to": "9999-12-30"})
    assert rejected.status_code == 400
    assert rejected.json()["code"] == "INVALID_DATE_RANGE"
    assert accepted.status_code == 200


def test_date_range_rejects_inverted_bounds_and_computes_utc_bounds(
    test_settings: Settings,
) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        resp = client.get(
            "/api/v1/probe/items",
            params={"date_from": "2026-12-26", "date_to": "2026-12-01"},
        )
    assert resp.status_code == 400
    assert resp.json() == {
        "detail": "date_from must be less than or equal to date_to.",
        "code": "INVALID_DATE_RANGE",
    }

    bounds = DateRangeParams(
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 1),
    ).to_utc_bounds()
    assert bounds == (
        datetime(2026, 12, 1, 0, 0, tzinfo=UTC),
        datetime(2026, 12, 2, 0, 0, tzinfo=UTC),
    )


def test_search_filter_handles_blank_and_rejects_control_characters(
    test_settings: Settings,
) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        blank_resp = client.get("/api/v1/probe/items", params={"search": "   "})
        assert blank_resp.status_code == 200
        assert blank_resp.json()["items"][0]["search"] is None

        bad_resp = client.get("/api/v1/probe/items", params={"search": "bad\x00query"})
        assert bad_resp.status_code == 400
        assert bad_resp.json()["code"] == "INVALID_FILTER_VALUE"


# ---------------------------------------------------------------------------
# KAN-187: Business-rule error format
# ---------------------------------------------------------------------------
def test_business_rule_error_returns_422_with_domain_code(test_settings: Settings) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        resp = client.get("/api/v1/probe/business-rule")
    assert resp.status_code == 422
    assert resp.json() == {
        "detail": "Cannot close job while parts custody is unresolved.",
        "code": "OUTSTANDING_PARTS_CUSTODY",
    }


# ---------------------------------------------------------------------------
# KAN-190: API versioning and deprecation headers
# ---------------------------------------------------------------------------
def test_api_v1_responses_include_version_header_and_cors_exposure(client: TestClient) -> None:
    resp = client.get("/api/v1/", headers={"Origin": "http://localhost:3000"})
    assert resp.status_code == 200
    assert resp.headers.get(API_VERSION_HEADER) == CURRENT_API_VERSION
    expose_headers = (resp.headers.get("access-control-expose-headers") or "").lower()
    assert "x-api-version" in expose_headers
    assert "deprecation" in expose_headers
    assert "sunset" in expose_headers


def test_deprecated_route_emits_rfc8594_headers(test_settings: Settings) -> None:
    app = _build_standards_test_app(test_settings)
    with TestClient(app) as client:
        resp = client.get("/api/v1/probe/legacy")
    assert resp.status_code == 200
    assert resp.headers.get(DEPRECATION_HEADER) == "true"
    assert resp.headers.get(SUNSET_HEADER) == "Wed, 30 Jun 2027 23:59:59 GMT"
    assert resp.headers.get("link") == '</api/v2/probe/modern>; rel="successor-version"'

    with pytest.raises(ValueError, match="sunset_http_date"):
        deprecated_route(sunset_http_date="   ")
