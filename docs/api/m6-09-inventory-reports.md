# M6-09 Stock Movement History & Inventory Reports API

- **Module:** M6-09 — Read-Only Stock Movement History Ledger & Inventory Reports
- **Database Schema:** Reuses existing `stock_movement`, `stock_balance`, `stock_location`, `part`, `part_issue`, `part_issue_item`, `part_consumption`, `part_return_item`, `service_job`, `technician`, and `app_user` tables from approved baseline `0001`, M4-01 revision `0002`, and M6-05 revision `0003`. **No additional migration required.**

---

## 1. Implemented Endpoints (Strictly Read-Only)

All M6-09 endpoints require `ManagementReportViewerDep` (`Permission.REPORTS_MANAGEMENT_VIEW`, granted exclusively to `StaffRole.MANAGER`). Movement history endpoints expose **`GET` only** — no `POST`, `PUT`, `PATCH`, or `DELETE` routes exist so historical ledger records cannot be edited through ordinary CRUD screens.

| Method | Path | Permission | Status | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/stock-movements` | `reports:management:view` (`MANAGER` only) | `200 OK` | Paginated chronological stock movement ledger (`created_at DESC, movement_id DESC`) filterable by `part_id`, `stock_location_id`, `technician_id`, `job_id`, `movement_type`, `date_from`, and `date_to`. |
| `GET` | `/api/v1/stock-movements/{movement_id}` | `reports:management:view` (`MANAGER` only) | `200 OK` | Full traceability detail for a single immutable `stock_movement` record. |
| `GET` | `/api/v1/inventory-reports/stock-by-location` | `reports:management:view` (`MANAGER` only) | `200 OK` | Paginated common `SHOP` stock balances reconciled live against the movement ledger (`quantity_on_hand`, `ledger_net_quantity`, `reconciliation_delta`, `is_balanced`, `outstanding_custody_quantity`, `is_low_stock`). |
| `GET` | `/api/v1/inventory-reports/technician-custody` | `reports:management:view` (`MANAGER` only) | `200 OK` | Organization-wide technician outstanding custody report reusing M6-08 reconciliation logic (optional `technician_id`, `unresolved_only=true`). |
| `GET` | `/api/v1/inventory-reports/low-stock` | `reports:management:view` (`MANAGER` only) | `200 OK` | Paginated reorder-level alert report for active catalogue parts where `quantity_on_hand <= reorder_level` (`OUT_OF_STOCK`, `BELOW_REORDER_LEVEL`, `AT_REORDER_LEVEL`; optional `out_of_stock_only`). |

---

## 2. Authorization & Data Visibility

- **Manager-only enforcement:** Both API (`ManagementReportViewerDep`) and service (`_require_inventory_report_viewer`) layers enforce active `StaffRole.MANAGER` with `Permission.REPORTS_MANAGEMENT_VIEW`.
  - Unauthenticated callers → `401 AUTHENTICATION_REQUIRED`.
  - `TECHNICIAN` and `FRONT_DESK` callers → `403 INSUFFICIENT_PERMISSIONS` (preserving organization-wide stock visibility boundaries; technicians continue viewing their own custody through M6-08 `/api/v1/parts-reconciliation/technicians/custody`).
- **Immutability:** Attempting `POST`, `PUT`, `PATCH`, or `DELETE` on `/api/v1/stock-movements*` returns `405 Method Not Allowed`.

---

## 3. Ledger Reconciliation & Single-SHOP Stock Rules

- **Balance-affecting vs. accountability-only movements:** Under the confirmed single common `SHOP` stock location policy:
  - **Balance-affecting incoming (`+qty`):** `to_location_id = SHOP` (`RECEIPT`, stock `ADJUSTMENT` increase, `GOOD` `RETURN`, `TRANSFER` in).
  - **Balance-affecting outgoing (`-qty`):** `from_location_id = SHOP` where `movement_type IN ('ISSUE', 'TRANSFER')` or `(movement_type = 'ADJUSTMENT' AND issue_item_id IS NULL)`.
  - **Post-issue field accountability (`0` `SHOP` balance impact):** `CONSUMPTION` (M6-06), `DAMAGE` returns (M6-07), and issue-linked discrepancy `ADJUSTMENT`/`DAMAGE` write-offs (M6-08) trace field custody without double-deducting `SHOP` stock.
- `GET /api/v1/inventory-reports/stock-by-location` verifies `reconciliation_delta = quantity_on_hand - ledger_net_quantity == 0.000` (`is_balanced = true`) live for every row.

---

## 4. M1 Index & View Coordination (`M1-06`, `M1-09`)

- **Existing baseline `0001` indexes leveraged:**
  - `stock_movement (part_id, created_at DESC)`, `(related_job_id, created_at DESC)`, `(from_location_id, created_at DESC)`, `(to_location_id, created_at DESC)`
  - `part_consumption (issue_item_id, consumed_at)`, `part_return_item (issue_item_id)`, `part_issue_item (request_item_id)`, `part_issue (part_request_id, issued_at)`
- **Optional future M1-06 / M1-09 coordination:** Adding composite indexes on `stock_movement (movement_type, created_at DESC)` and `stock_movement (issue_item_id)` can further optimize large-volume ledger filtering. Report response schemas align with M1-09's planned `vw_stock_by_location` and `vw_part_issue_reconciliation` views so M1 can wire live SQL views without breaking API contracts.

---

## 5. Validation & Error Responses

| HTTP | Code | Condition |
|---|---|---|
| `400` | `INVALID_DATE_RANGE` | `date_from > date_to` or `date_to == 9999-12-31` (`DateRangeDep`). |
| `401` | `AUTHENTICATION_REQUIRED` | Missing, invalid, expired, or revoked Bearer token. |
| `403` | `INSUFFICIENT_PERMISSIONS` / `ACCOUNT_INACTIVE` | Non-Manager (`TECHNICIAN`/`FRONT_DESK`) or inactive account. |
| `404` | `STOCK_MOVEMENT_NOT_FOUND` | Unknown `movement_id`. |
| `405` | `METHOD_NOT_ALLOWED` | Attempted write (`POST`/`PUT`/`PATCH`/`DELETE`) against immutable ledger endpoints. |
| `422` | `VALIDATION_ERROR` | Invalid UUID, `movement_type`, date format, or pagination bounds. |
