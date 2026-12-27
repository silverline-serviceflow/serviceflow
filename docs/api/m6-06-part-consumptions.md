# M6-06 Parts Consumption API (`KAN-342`)

- **Module:** M6-06 (`KAN-342`) — Technician Parts Consumption Recording & Retrieval
- **Database Schema:** Reuses existing `part_consumption`, `part_issue_item`, `part_issue`, `part_return_item`, `stock_movement`, and `audit_log` tables from approved baseline `0001` and M6-05 revision `0003`. **No additional migration required.**

---

## 1. Implemented Endpoints

All endpoints live under `/api/v1/part-consumptions` and reuse existing RBAC permissions (`Permission.PARTS_CONSUMPTION_RECORD` and `Permission.PARTS_CONSUMPTION_VIEW`).

| Method | Path | Permission | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/part-consumptions` | `parts_consumption:record` (`TECHNICIAN` only) | `201 Created` | Atomically record consumption against an issued part line, write a `CONSUMPTION` `stock_movement`, and log `PART_CONSUMED` audit entry. |
| `GET` | `/api/v1/part-consumptions` | `parts_consumption:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Paginated consumption history (`consumed_at DESC, consumption_id DESC`) with optional `issue_item_id`, `part_issue_id`, `job_id`, and `technician_id` filters. |
| `GET` | `/api/v1/part-consumptions/issue-items/{issue_item_id}/outstanding` | `parts_consumption:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Outstanding accountability breakdown (`issued - consumed - returned`) for an issued line item. |
| `GET` | `/api/v1/part-consumptions/{consumption_id}` | `parts_consumption:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Full detail for a specific consumption record. |

---

## 2. Authorization & Ownership Rules

- **Recording (`POST`):** Enforced via `PartsConsumptionRecorderDep` (`Permission.PARTS_CONSUMPTION_RECORD` — `TECHNICIAN` only) and service-layer `_require_consumption_recorder`. `MANAGER`-only and `FRONT_DESK` accounts receive `403 INSUFFICIENT_PERMISSIONS`; unauthenticated requests receive `401 AUTHENTICATION_REQUIRED`.
- **Viewing (`GET`):** Enforced via `PartsConsumptionViewerDep` (`Permission.PARTS_CONSUMPTION_VIEW` — `TECHNICIAN` and `MANAGER`; `FRONT_DESK` receives `403`).
- **Technician ownership & IDOR defense:**
  - `consumed_by_technician_id` and `recorded_by_user_id` are always derived from the authenticated session (`ConfigDict(extra="forbid")` rejects forged fields).
  - Recording consumption on another technician's `issue_item_id` returns `403 ISSUE_ITEM_NOT_OWNED_BY_TECHNICIAN` before exposing job status or balance.
  - Non-Manager Technicians viewing another technician's `consumption_id` or `issue_item_id` receive `404` (zero-leakage IDOR defense); filtering by another `technician_id` returns `403 CROSS_TECHNICIAN_ACCESS_FORBIDDEN`.

---

## 3. Single-Location Stock & Accountability Behavior (`BR-017`, `BR-019`, `BR-023`)

- **No double stock deduction:** Under the confirmed single common `SHOP` location design (no `TECHNICIAN_CUSTODY` locations), `stock_balance` at `SHOP` is deducted once when parts are issued in M6-05. Recording consumption does **not** deduct `stock_balance` a second time.
- **Derived outstanding accountability (`BR-019`):** For each `part_issue_item`, outstanding quantity is calculated transactionally as:
  `outstanding_quantity = issued_quantity - SUM(part_consumption.consumed_quantity) - SUM(part_return_item.returned_quantity)`.
- **Append-only movement ledger (`BR-023`):** Each consumption atomically writes a `stock_movement` entry (`movement_type = 'CONSUMPTION'`, `from_location_id = SHOP`, `to_location_id = NULL`, `related_job_id`, `issue_item_id`, `consumption_id`, `performed_by_user_id`, `quantity = consumed_quantity`).
- **Concurrency & atomicity:** Serialized per `issue_item_id` using 64-bit PostgreSQL `pg_advisory_xact_lock(hashtextextended(...))` (with SQLite `threading.Lock` fallback) + `SELECT ... FOR UPDATE` on `part_issue_item`. Header/consumption insert, movement insert, and `PART_CONSUMED` `audit_log` commit or roll back atomically in one transaction.

---

## 4. Request & Response Behavior

### `POST /api/v1/part-consumptions` Request Body (`ConfigDict(extra="forbid")`)

| Field | Type | Required | Constraints |
|---|---|---|---|
| `issue_item_id` | `UUID` | Yes | Must reference an existing `part_issue_item` issued to the authenticated technician. |
| `consumed_quantity` | `Decimal` | Yes | Strictly `> 0`, `<= 999999999.999`, max 3 decimal places (`NUMERIC(12,3)`), finite, non-boolean. |
| `job_id` | `UUID \| null` | No | Optional cross-check against `part_request.job_id` (`422 ISSUE_ITEM_JOB_MISMATCH` on mismatch). |
| `notes` | `string \| null` | No | Max 500 characters; trimmed; rejects ASCII control chars and reserved `[REF:` prefix. |
| `reference_code` | `string \| null` | No | 1–100 characters; normalized uppercase; rejects `[`, `]`, and control chars; provides retry idempotency per `issue_item_id`. |

### `PartConsumptionResponse` (`POST` `201`, `GET /{consumption_id}` `200`, `GET` list item)

Returns `consumption_id`, `issue_item_id`, `part_issue_id`, `part_request_id`, `job_id`, `job_number`, `job_status`, `part_id`, `sku`, `part_name`, `unit_of_measure`, `consumed_by_technician_id`, `consumed_by_technician_employee_code`, `consumed_by_technician_name`, `recorded_by_user_id`, `consumed_quantity`, `issued_quantity`, `total_consumed_quantity`, `total_returned_quantity`, `outstanding_quantity`, `movement_id`, `consumed_at` (UTC), and `notes`.

### `IssueItemOutstandingResponse` (`GET /issue-items/{issue_item_id}/outstanding` `200`)

Returns `issue_item_id`, `part_issue_id`, `part_request_id`, `job_id`, `job_number`, `job_status`, `part_id`, `sku`, `part_name`, `unit_of_measure`, `issued_to_technician_id`, `issued_to_technician_employee_code`, `issued_to_technician_name`, `issued_quantity`, `total_consumed_quantity`, `total_returned_quantity`, `outstanding_quantity`, and `consumption_count`.

---

## 5. Validation & Error Responses

- Quantities use `Decimal` `NUMERIC(12,3)` (`> 0`, `<= 999999999.999`, at most 3 decimal places, no booleans/NaN/Infinity, no silent rounding).
- Service job must be in an eligible active work status (`ASSIGNED`, `IN_PROGRESS`, or `ON_HOLD`); optional `job_id` in request payload is cross-checked against `part_request.job_id`.
- Optional `reference_code` provides retry idempotency (`409 DUPLICATE_PART_CONSUMPTION`); `notes` reject ASCII control characters and reserved `[REF:` prefixes.

| HTTP | Code | Condition |
|---|---|---|
| `401` | `AUTHENTICATION_REQUIRED` | Missing, invalid, expired, or revoked Bearer token. |
| `403` | `INSUFFICIENT_PERMISSIONS` / `TECHNICIAN_PROFILE_REQUIRED` / `TECHNICIAN_NOT_ACTIVE` | Caller lacks permission or active technician profile. |
| `403` | `ISSUE_ITEM_NOT_OWNED_BY_TECHNICIAN` / `CROSS_TECHNICIAN_ACCESS_FORBIDDEN` | Cross-technician write or probe attempt. |
| `404` | `ISSUE_ITEM_NOT_FOUND` / `PART_CONSUMPTION_NOT_FOUND` | Missing resource (or cross-technician read IDOR). |
| `409` | `NO_OUTSTANDING_QUANTITY` | Outstanding issued quantity is already `0.000`. |
| `409` | `DUPLICATE_PART_CONSUMPTION` | Duplicate `reference_code` for the same `issue_item_id`. |
| `422` | `CONSUMED_QUANTITY_EXCEEDS_OUTSTANDING` | Consumed quantity exceeds `issued - consumed - returned`. |
| `422` | `ISSUE_ITEM_JOB_MISMATCH` / `JOB_NOT_ELIGIBLE_FOR_CONSUMPTION` | Supplied `job_id` mismatch or job in ineligible status (`COMPLETED`/`CANCELLED`/`CLOSED`). |
| `422` | `VALIDATION_ERROR` / `INVALID_CONSUMED_QUANTITY` / `INVALID_CONSUMPTION_NOTES` | Invalid payload, quantity, precision, or forged extra fields. |
