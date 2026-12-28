# Silverline ServiceFlow — Shared API Response, Pagination & Error Conventions (`M3-06`)

This document defines the shared REST API conventions for **M2 (Frontend)** and **M3–M6 (Backend)** so every endpoint behaves consistently across modules.

---

## 1. Success Response Conventions (`KAN-186`)

- **Content type:** `application/json` with `snake_case` field names matching Pydantic v2 schemas and PostgreSQL column names.
- **Timestamps:** ISO-8601 UTC (`TIMESTAMPTZ`, e.g., `"2026-12-26T18:30:00Z"`).
- **Money & quantities:** Exact decimal values (`NUMERIC(12,2)` for money, `NUMERIC(12,3)` for part quantities); never floating-point approximations.
- **Correlation & version headers:** Every HTTP response includes `X-Request-ID`; every `/api/v1/*` response includes `X-API-Version: v1`.

### HTTP Status Codes
| Status | Usage | Body |
|---|---|---|
| `200 OK` | Successful `GET`, `PATCH`, `PUT`, or explicit `POST` action (e.g., `/auth/login`, `/auth/logout`) | Resource object, paginated envelope, or `MessageResponse` |
| `201 Created` | Resource creation (`POST /api/v1/users`, `POST /api/v1/service-requests`, etc.) | Created resource object |
| `204 No Content` | Deletion or state transition returning no body | Empty body |

### Single Resource Example (`200 OK` / `201 Created`)
```json
{
  "user_id": "2c2b6d90-2a4a-4cf0-91fd-66974f524c10",
  "full_name": "Amal Perera",
  "email": "amal@silverline.lk",
  "username": "amal.perera",
  "phone": "+94770000001",
  "is_active": true,
  "roles": ["MANAGER"],
  "created_at": "2026-12-26T10:15:00Z",
  "last_login_at": "2026-12-26T18:00:00Z"
}
```

### Explicit Action Confirmation (`MessageResponse`)
```json
{
  "detail": "Successfully logged out."
}
```

---

## 2. Validation & Business-Rule Errors (`KAN-187`)

All errors fail closed and **never** expose stack traces, SQL queries, passwords, tokens, or secrets.

### Standard Error Envelope (`ErrorResponse`)
```json
{
  "detail": "Safe human-readable error message.",
  "code": "DESCRIPTIVE_ERROR_CODE"
}
```

### Request Validation Error (`422 Unprocessable Content`)
Returned automatically by FastAPI/Pydantic via `app/core/exceptions.py`. Raw user inputs, internal `ctx` objects, and external Pydantic documentation URLs are stripped:
```json
{
  "detail": "Request validation failed.",
  "code": "VALIDATION_ERROR",
  "errors": [
    {
      "loc": ["body", "email"],
      "msg": "value is not a valid email address",
      "type": "value_error"
    }
  ]
}
```

### Business-Rule Violation (`422` via `BusinessRuleError`)
Use `BusinessRuleError(message="...", code="...")` for domain rules that pass schema validation but violate workflow constraints (e.g., invalid job status transition, self-approval attempt, insufficient custody balance):
```json
{
  "detail": "Cannot deactivate your own manager account.",
  "code": "SELF_DEACTIVATION_FORBIDDEN"
}
```

### Standard Error Status Mapping
| Status | Exception Class | Default `code` | Notes |
|---|---|---|---|
| `400` | `BadRequestError` | `BAD_REQUEST` | Invalid query parameters (`INVALID_SORT_FIELD`, `INVALID_DATE_RANGE`) |
| `401` | `UnauthorizedError` | `AUTHENTICATION_REQUIRED` | Always includes `WWW-Authenticate: Bearer`; also `INVALID_CREDENTIALS`, `TOKEN_EXPIRED`, `INVALID_TOKEN`, `TOKEN_REVOKED`, `ACCOUNT_INACTIVE` |
| `403` | `ForbiddenError` | `FORBIDDEN` | Authenticated active staff lacking role/permission (`INSUFFICIENT_ROLE`, `INSUFFICIENT_PERMISSIONS`) |
| `404` | `NotFoundError` | `NOT_FOUND` | Missing resource |
| `409` | `ConflictError` | `CONFLICT` | Uniqueness or concurrency conflict (`DUPLICATE_USERNAME`, `DUPLICATE_EMAIL`) |
| `422` | `BusinessRuleError` / `RequestValidationError` | `BUSINESS_RULE_VIOLATION` / `VALIDATION_ERROR` | Domain rule failure vs payload validation |
| `429` | `TooManyRequestsError` | `RATE_LIMIT_EXCEEDED` / `ACCOUNT_TEMPORARILY_LOCKED` | Includes `Retry-After` header |
| `500` | Unhandled exception handler | `INTERNAL_SERVER_ERROR` | Logged once with `request_id` and traceback server-side; generic client body |
| `503` | `ServiceUnavailableError` / DB connectivity handler | `SERVICE_UNAVAILABLE` / `DATABASE_UNAVAILABLE` / `AUTH_SERVICE_UNAVAILABLE` / `AUTH_BUSY` | Safe transient unavailability (`AUTH_BUSY` includes `Retry-After`) |

---

## 3. Pagination & Sorting Conventions (`KAN-188`)

### Query Parameters
- `page`: 1-indexed integer (`1`–`1000000`, default `1`)
- `page_size`: integer (`1`–`100`, default `20`)
- `sort_by`: strictly validated against a per-endpoint allowlist via `create_sort_dependency(...)` (unknown values return `400 INVALID_SORT_FIELD`)
- `sort_order`: `asc` or `desc` (default `desc`)

### Paginated Envelope (`PaginatedResponse[T]`)
Aligned with `frontend/src/types/api.ts`:
```json
{
  "items": [
    {
      "user_id": "2c2b6d90-2a4a-4cf0-91fd-66974f524c10",
      "username": "amal.perera"
    }
  ],
  "total": 42,
  "page": 1,
  "page_size": 20,
  "total_pages": 3
}
```

### Example Request
```http
GET /api/v1/users?page=1&page_size=20&sort_by=created_at&sort_order=desc
Authorization: Bearer <access_token>
```

---

## 4. Filtering Conventions (`KAN-189`)

- **Exact / enum filters:** Lowercase `snake_case` query parameters matching domain fields (e.g., `role=TECHNICIAN`, `is_active=true`, `status=IN_PROGRESS`).
- **Text search:** `search` (trimmed, max 100 chars, control characters rejected with `400 INVALID_FILTER_VALUE`, matched case-insensitively across documented searchable fields).
- **Date ranges:** `date_from` and `date_to` in ISO calendar format (`YYYY-MM-DD`, UTC inclusive).
  - Enforces `date_from <= date_to` (otherwise `400 INVALID_DATE_RANGE`).
  - Use `date_range.to_utc_bounds()` to produce `(start_inclusive_utc, end_exclusive_utc)` for index-friendly PostgreSQL `TIMESTAMPTZ` queries (`col >= start AND col < end_exclusive`).

### Example Request
```http
GET /api/v1/users?is_active=true&role=TECHNICIAN&search=silva&page=1&page_size=10
Authorization: Bearer <access_token>
```

---

## 5. API Versioning & Deprecation (`KAN-190`)

- **URL major versioning:** All business endpoints live under `/api/v1/`. Root operational probes (`/health/live`, `/health/ready`) remain unversioned.
- **Version header:** All `/api/v1/*` responses carry `X-API-Version: v1`.
- **Backwards compatibility inside `v1`:**
  - Adding optional request fields or additive response fields is non-breaking.
  - Renaming/removing fields, changing field types, or changing error contracts requires a new major prefix (`/api/v2/`).
- **Deprecation headers (RFC 8594):** Any endpoint scheduled for retirement uses `Depends(deprecated_route(sunset_http_date="...", successor_path="..."))` from `app/core/versioning.py`, which emits:
  - `Deprecation: true`
  - `Sunset: <HTTP-date>` (e.g., `Wed, 30 Jun 2027 23:59:59 GMT`)
  - `Link: </api/v2/...>; rel="successor-version"` (when a replacement exists)

---

## 6. Reusable Backend Primitives (`KAN-191`)

M4, M5, and M6 routers should reuse these shared helpers directly:

```python
from fastapi import APIRouter, Depends

from app.api.dependencies import ManagerUserDep
from app.api.query_params import (
    DateRangeDep,
    PaginationDep,
    SearchQueryDep,
    SortParams,
    create_sort_dependency,
)
from app.schemas.common import PaginatedResponse, SortOrder

router = APIRouter(prefix="/example", tags=["Example"])

ExampleSortDep = create_sort_dependency(
    allowed_fields=("created_at", "status"),
    default_field="created_at",
    default_order=SortOrder.DESC,
)


@router.get("/", response_model=PaginatedResponse[dict[str, str]])
def list_example(
    _user: ManagerUserDep,
    pagination: PaginationDep,
    date_range: DateRangeDep,
    search: SearchQueryDep,
    sort: SortParams = Depends(ExampleSortDep),
) -> PaginatedResponse[dict[str, str]]:
    start_utc, end_exclusive_utc = date_range.to_utc_bounds()
    ...
```
