# M6-07 Unused and Damaged Parts Returns API

- **Module:** M6-07 — Technician Unused, Damaged, and Defective Parts Returns & Role-Scoped Retrieval
- **Database Schema:** Reuses existing `part_return`, `part_return_item`, `part_issue`, `part_issue_item`, `part_consumption`, `stock_balance`, `stock_movement`, and `audit_log` tables from approved baseline `0001` and M6-05 revision `0002`. **No additional migration required.**

---

## 1. Implemented Endpoints

All endpoints live under `/api/v1/part-returns` and reuse existing RBAC permissions (`Permission.PARTS_RETURN_RECORD` and `Permission.PARTS_RETURN_VIEW`).

| Method | Path | Permission | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/part-returns` | `parts_return:record` (`TECHNICIAN` only) | `201 Created` | Atomically record unused (`GOOD`), `DAMAGED`, or `DEFECTIVE` returned items against a `part_issue`, restock `SHOP` balance for `GOOD` items only, write `RETURN`/`DAMAGE` movements, and log `PART_RETURNED` audit entry. |
| `GET` | `/api/v1/part-returns` | `parts_return:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Paginated return history (`returned_at DESC, part_return_id DESC`) with optional `part_issue_id`, `issue_item_id`, `job_id`, `technician_id`, and `item_condition` filters. |
| `GET` | `/api/v1/part-returns/issues/{part_issue_id}/returnable` | `parts_return:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Per-item returnable breakdown (`issued`, `consumed`, `returned_good`, `returned_damaged`, `returned_defective`, `total_returned`, `outstanding`) for a `part_issue` batch. |
| `GET` | `/api/v1/part-returns/{part_return_id}` | `parts_return:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Full return header and item details (ownership-scoped for Technician; org-wide for Manager). |

---

## 2. Authorization & Ownership Rules

- **Recording (`POST`):** Enforced via `PartsReturnRecorderDep` (`Permission.PARTS_RETURN_RECORD` — `TECHNICIAN` only, including dual-role `MANAGER + TECHNICIAN`) and service-layer `_require_return_recorder`. `MANAGER`-only and `FRONT_DESK` accounts receive `403 INSUFFICIENT_PERMISSIONS`; unauthenticated requests receive `401 AUTHENTICATION_REQUIRED`.
- **Viewing (`GET`):** Enforced via `PartsReturnViewerDep` (`Permission.PARTS_RETURN_VIEW` — `TECHNICIAN` and `MANAGER`; `FRONT_DESK` receives `403`).
- **Ownership, receiver & IDOR defense:**
  - `returned_by_technician_id` is always derived from the authenticated technician session (`ConfigDict(extra="forbid")` rejects forged fields).
  - `received_by_user_id` optionally designates the active `MANAGER` receiving the returned stock; when omitted, it defaults to the active issuing `MANAGER` (`part_issue.issued_by_user_id`). Non-existent users return `404 RECEIVING_USER_NOT_FOUND`; inactive or non-Manager users return `422 INVALID_RECEIVING_USER`.
  - Returning items on another technician's `part_issue_id` returns `403 PART_ISSUE_NOT_OWNED_BY_TECHNICIAN` before exposing job status or balances.
  - Non-Manager Technicians viewing another technician's `part_return_id` or `part_issue_id` receive `404` (zero-leakage IDOR defense); filtering by another `technician_id` returns `403 CROSS_TECHNICIAN_ACCESS_FORBIDDEN`.

---

## 3. Condition-Based Stock Policy & Accountability (`BR-018`, `BR-019`, `BR-023`, `BR-024`)

Aligned with the confirmed single common `SHOP` stock location policy (no `TECHNICIAN_CUSTODY` or extra quarantine locations):

- **`GOOD` returns (unused, usable stock):**
  - Atomically **restocks** `stock_balance.quantity_on_hand` at the single common `SHOP` location (using `SELECT ... FOR UPDATE` + compare-and-swap).
  - Writes a `stock_movement` row with `movement_type = 'RETURN'`, `from_location_id = NULL`, `to_location_id = SHOP`, `related_job_id`, `issue_item_id`, `return_item_id`, `performed_by_user_id`, and `quantity = returned_quantity`.
- **`DAMAGED` and `DEFECTIVE` returns:**
  - **Never** automatically added back to usable `SHOP` `stock_balance` (`restocked_to_shop = false`, `shop_balance_after = null`).
  - Writes a `stock_movement` row with `movement_type = 'DAMAGE'`, `from_location_id = SHOP`, `to_location_id = NULL`, `related_job_id`, `issue_item_id`, `return_item_id`, `performed_by_user_id`, and `quantity = returned_quantity`.
- **Derived outstanding accountability (`BR-019`):** For each `part_issue_item`, cumulative returned quantity across all lines in a return batch plus prior consumed and returned quantities cannot exceed `issued_quantity`:
  `outstanding_quantity = issued_quantity - SUM(part_consumption.consumed_quantity) - SUM(part_return_item.returned_quantity)`.
- **Job status eligibility:** Permitted for `ASSIGNED`, `IN_PROGRESS`, `ON_HOLD`, `COMPLETED`, and `CANCELLED` jobs (so leftover parts can be returned on cancelled or completed jobs prior to closure); rejected on `CLOSED` and pre-assignment jobs (`422 JOB_NOT_ELIGIBLE_FOR_RETURN`).
- **Concurrency & atomicity:** Serialized via 64-bit PostgreSQL `pg_advisory_xact_lock(hashtextextended(...))` (SQLite `threading.Lock` fallback), `SELECT ... FOR UPDATE` on targeted `part_issue_item` rows (ordered by `issue_item_id ASC`, serializing against concurrent M6-06 consumptions and M6-07 returns), and `SELECT ... FOR UPDATE` on `SHOP` `stock_balance` rows (ordered by `part_id ASC` for `GOOD` returns). Header, return items, balance updates, movement inserts, and `PART_RETURNED` `audit_log` commit or roll back in one transaction.

---

## 4. Request & Response Behavior

### `POST /api/v1/part-returns` Request Body (`ConfigDict(extra="forbid")`)

| Field | Type | Required | Constraints |
|---|---|---|---|
| `part_issue_id` | `UUID` | Yes | Must reference an existing `part_issue` issued to the authenticated technician. |
| `received_by_user_id` | `UUID \| null` | No | Active `MANAGER` receiving the returned parts; defaults to the active issuing `MANAGER`. |
| `items` | `list[CreatePartReturnItemInput]` | Yes | 1–100 items; unique `(issue_item_id, item_condition)` pairs within a batch (splitting one `issue_item_id` across `GOOD`/`DAMAGED`/`DEFECTIVE` is supported). |
| `items[].issue_item_id` | `UUID` | Yes | Must belong to `part_issue_id`. |
| `items[].returned_quantity` | `Decimal` | Yes | Strictly `> 0`, `<= 999999999.999`, max 3 decimal places (`NUMERIC(12,3)`), finite, non-boolean. |
| `items[].item_condition` | `enum` | Yes | One of `GOOD`, `DAMAGED`, `DEFECTIVE`. |
| `items[].notes` | `string \| null` | No | Max 500 characters; rejects ASCII control chars. |
| `notes` | `string \| null` | No | Max 500 characters; rejects ASCII control chars and reserved `[REF:` prefix. |
| `reference_code` | `string \| null` | No | 1–100 characters; normalized uppercase; rejects `[`, `]`, control chars; retry idempotency per `part_issue_id`. |

### `PartReturnResponse` (`POST` `201`, `GET /{part_return_id}` `200`, `GET` list item)

Returns `part_return_id`, `part_issue_id`, `part_request_id`, `job_id`, `job_number`, `job_status`, `returned_by_technician_id`, `returned_by_technician_employee_code`, `returned_by_technician_name`, `received_by_user_id`, `received_by_user_name`, `returned_at` (UTC), `notes`, and `items[]` (each containing `return_item_id`, `issue_item_id`, `part_id`, `sku`, `part_name`, `unit_of_measure`, `returned_quantity`, `item_condition`, `restocked_to_shop`, `movement_id`, `movement_type`, `shop_balance_after`, `issued_quantity`, `total_consumed_quantity`, `total_returned_quantity`, `outstanding_quantity`, `notes`).

---

## 5. Error Responses

| HTTP | Code | Condition |
|---|---|---|
| `401` | `AUTHENTICATION_REQUIRED` | Missing, invalid, expired, or revoked Bearer token. |
| `403` | `INSUFFICIENT_PERMISSIONS` / `TECHNICIAN_PROFILE_REQUIRED` / `TECHNICIAN_NOT_ACTIVE` | Caller lacks permission or active technician profile. |
| `403` | `PART_ISSUE_NOT_OWNED_BY_TECHNICIAN` / `CROSS_TECHNICIAN_ACCESS_FORBIDDEN` | Cross-technician write or query filter probe. |
| `404` | `PART_ISSUE_NOT_FOUND` / `PART_RETURN_NOT_FOUND` / `RECEIVING_USER_NOT_FOUND` | Missing resource (or cross-technician read IDOR). |
| `409` | `NO_OUTSTANDING_QUANTITY` | Outstanding issued quantity is already `0.000`. |
| `409` | `DUPLICATE_PART_RETURN` | Duplicate `reference_code` for the same `part_issue_id`. |
| `409` | `CONCURRENT_STOCK_UPDATE` | Compare-and-swap detected a concurrent `SHOP` balance update during `GOOD` restocking. |
| `422` | `RETURNED_QUANTITY_EXCEEDS_OUTSTANDING` | Cumulative return quantity exceeds `issued - consumed - returned`. |
| `422` | `INVALID_ISSUE_ITEM_ID` / `DUPLICATE_RETURN_ITEM_CONDITION` | Item does not belong to `part_issue_id` or duplicates `(issue_item_id, item_condition)`. |
| `422` | `INVALID_RECEIVING_USER` / `RECEIVING_USER_REQUIRED` | Receiving user is inactive or not a `MANAGER`. |
| `422` | `JOB_NOT_ELIGIBLE_FOR_RETURN` | Service job is `CLOSED` or not yet assigned. |
| `422` | `VALIDATION_ERROR` / `INVALID_RETURNED_QUANTITY` / `INVALID_ITEM_CONDITION` / `INVALID_RETURN_NOTES` | Invalid payload, condition, precision, or forged extra fields. |
