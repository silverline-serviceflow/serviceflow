# M6-05 Parts Issue API (`KAN-341`)

- **Module:** M6-05 (`KAN-341`) — Manager Parts Issue from Common SHOP Stock
- **Status:** IMPLEMENTATION COMPLETE – LOCAL VERIFICATION COMPLETE – POSTGRESQL 17 VERIFICATION PENDING.
- **Database Migration:** Child Alembic revision `0003` (`0003_make_part_issue_destination_location_nullable.py`, `down_revision = "0002"`). Baseline migration `0001` and M4-01 sequence migration `0002` are unmodified.

---

## 1. Implemented Endpoints

All endpoints live under `/api/v1/part-issues` and require `PartsIssuerDep` (`Permission.PARTS_ISSUE`, granted exclusively to `StaffRole.MANAGER`).

| Method | Path | Status | Description |
|---|---|---|---|
| `POST` | `/api/v1/part-issues` | `201 Created` | Atomically issue approved parts from the common `SHOP` location, deduct `stock_balance`, write `ISSUE` `stock_movement` rows, and record `PART_ISSUED` audit log. |
| `GET` | `/api/v1/part-issues` | `200 OK` | Paginated part issue history with optional `part_request_id`, `job_id`, and `technician_id` filters (`issued_at DESC, part_issue_id DESC`). |
| `GET` | `/api/v1/part-issues/requests/{part_request_id}/summary` | `200 OK` | Issuance eligibility and approved vs total issued vs remaining approved quantities per item (`SD-006` / `BR-016`). |
| `GET` | `/api/v1/part-issues/{part_issue_id}` | `200 OK` | Full header and line-item details for a specific part issue batch. |

---

## 2. Authorization Requirements

- **Manager-only RBAC:** Enforced at both API (`PartsIssuerDep` / `Permission.PARTS_ISSUE`) and service (`_require_parts_issuer`) layers.
  - Unauthenticated requests → `401 AUTHENTICATION_REQUIRED`.
  - `TECHNICIAN` and `FRONT_DESK` users → `403 INSUFFICIENT_PERMISSIONS`.
- **Server-derived identities:** `issued_by_user_id` is derived from the authenticated Manager's JWT (`actor.user_id`), `issued_to_technician_id` is derived from `part_request.requested_by_technician_id` (`BR-021`), and `source_location_id` is resolved strictly to the single common `SHOP` location. Request payloads enforce `ConfigDict(extra="forbid")`.

---

## 3. Single-Location Issue & Stock Deduction Workflow

Aligned with the confirmed single common `SHOP` stock location policy (no `TECHNICIAN_CUSTODY` locations) and Alembic revision `0003`:

1. Acquire request-level advisory lock (`pg_advisory_xact_lock(hashtextextended(...))` on PostgreSQL; per-key `threading.Lock` on SQLite) and `SELECT ... FOR UPDATE OF part_request` on `part_request`.
2. Validate `part_request.request_status ∈ {'APPROVED', 'PARTIALLY_APPROVED'}`.
3. Acquire a row-level `SELECT ... FOR SHARE` lock on the associated `service_job` row within the same transaction and validate `service_job.current_status ∈ {'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD'}` (`422 JOB_NOT_ELIGIBLE_FOR_PART_ISSUE`), preventing concurrent completion or closure while parts are being issued.
4. Validate optional `reference_code` uniqueness (`409 DUPLICATE_PART_ISSUE`) and the single common `SHOP` `stock_location` exists with `is_active = TRUE`.
5. Lock targeted `part_request_item` rows (`FOR UPDATE`), confirm `item_status ∈ {'APPROVED', 'PARTIALLY_APPROVED'}`, and calculate `remaining_approved = approved_quantity - SUM(previous part_issue_item.issued_quantity)`. Reject when `remaining_approved <= 0` (`409 NO_REMAINING_APPROVED_QUANTITY`) or `issued_quantity > remaining_approved` (`422 ISSUED_QUANTITY_EXCEEDS_APPROVED`).
6. Lock targeted `part` rows (`FOR SHARE`, sorted by `part_id ASC`) and `SHOP` `stock_balance` rows (`FOR UPDATE`, sorted by `part_id ASC` to prevent deadlocks). Verify parts are active, opening stock exists (`422 OPENING_STOCK_REQUIRED` — never auto-created), and `quantity_on_hand >= issued_quantity` (`422 INSUFFICIENT_STOCK`).
7. Inside one atomic transaction:
   - Insert `part_issue` (`source_location_id = SHOP`, `destination_location_id = NULL`, `issued_by_user_id = actor.user_id`, `issued_to_technician_id = part_request.requested_by_technician_id`, UTC `issued_at`).
   - Insert each `part_issue_item`.
   - Deduct `stock_balance.quantity_on_hand` at `SHOP` using compare-and-swap (`WHERE quantity_on_hand = prev_qty`, enforcing `>= 0`).
   - Insert append-only `stock_movement` (`movement_type = 'ISSUE'`, `from_location_id = SHOP`, `to_location_id = NULL`, `related_job_id`, `issue_item_id`, `performed_by_user_id`, positive `quantity`).
   - Append `audit_log` (`action_type = 'PART_ISSUED'`, `commit=False`).
   - Commit once; any error rolls back all changes cleanly.

---

## 4. Partial & Multi-Batch Issuing (`SD-006`, `BR-016`)

- Approved items can be issued in one full batch or multiple partial batches until `remaining_approved_quantity == 0.000`.
- Each batch records its own `part_issue` header, `part_issue_item` rows, and `ISSUE` `stock_movement` ledger entries while preserving full history.
- Optional `reference_code` provides idempotency protection for retried partial batches (`409 DUPLICATE_PART_ISSUE`).

---

## 5. Validation & Error Responses

- Quantities use `Decimal` `NUMERIC(12,3)` precision (`> 0`, `<= 999999999.999`, at most 3 decimal places, no booleans/NaN/Infinity, no silent rounding).
- Issue notes reject ASCII control characters and reserved `[REF:` prefixes.

| HTTP | Code | Condition |
|---|---|---|
| `401` | `AUTHENTICATION_REQUIRED` | Missing, invalid, expired, or revoked Bearer token. |
| `403` | `INSUFFICIENT_PERMISSIONS` | Caller lacks `Permission.PARTS_ISSUE` (Technician / Front Desk). |
| `404` | `PART_REQUEST_NOT_FOUND` / `PART_ISSUE_NOT_FOUND` / `PART_NOT_FOUND` | Missing resource. |
| `409` | `NO_REMAINING_APPROVED_QUANTITY` | Approved item has already been fully issued. |
| `409` | `DUPLICATE_PART_ISSUE` | Duplicate `reference_code` for the same part request. |
| `409` | `CONCURRENT_STOCK_UPDATE` | Compare-and-swap detected a concurrent balance update. |
| `422` | `PART_REQUEST_NOT_APPROVED` / `REQUEST_ITEM_NOT_APPROVED` | Request or line item is `PENDING`, `REJECTED`, or `CANCELLED`. |
| `422` | `JOB_NOT_ELIGIBLE_FOR_PART_ISSUE` | Associated service job is not in `ASSIGNED`, `IN_PROGRESS`, or `ON_HOLD` status (e.g., `COMPLETED`, `CLOSED`, `CANCELLED`). |
| `422` | `ISSUED_QUANTITY_EXCEEDS_APPROVED` | Requested issue quantity exceeds remaining approved quantity. |
| `422` | `OPENING_STOCK_REQUIRED` | No opening stock balance exists at the common `SHOP` location for the part. |
| `422` | `INSUFFICIENT_STOCK` | `SHOP` stock balance is lower than `issued_quantity`. |
| `422` | `SHOP_LOCATION_NOT_FOUND` / `INACTIVE_STOCK_LOCATION` / `INACTIVE_PART` | Missing/inactive `SHOP` location or inactive catalogue part. |
| `422` | `VALIDATION_ERROR` / `INVALID_ISSUED_QUANTITY` / `INVALID_REQUEST_ITEM_ID` / `DUPLICATE_REQUEST_ITEM_IN_ISSUE` | Invalid payload, quantity, precision, or item reference. |

---

## 6. Migration `0003` Downgrade Safety & PostgreSQL 17 Verification

- **NULL-record downgrade safeguard:** Migration `0003` (`0003_make_part_issue_destination_location_nullable.py`, `down_revision = "0002"`) explicitly checks `SELECT COUNT(*) FROM part_issue WHERE destination_location_id IS NULL` before executing `ALTER TABLE ... SET NOT NULL`. If any single-SHOP issue rows with `NULL` `destination_location_id` exist, `alembic downgrade 0002` aborts cleanly with a `RuntimeError` so no data is silently lost and the schema is never left partially modified.
- **PostgreSQL 17 verification:** Automated live PostgreSQL 17 migration, NULL-record downgrade, transaction rollback, `FOR UPDATE` / `pg_advisory_xact_lock(hashtextextended(...))` locking, and concurrency tests live in `backend/tests/test_part_issues_postgres_integration.py` and execute in GitHub Actions CI (`Backend and PostgreSQL 17`, `RUN_DB_INTEGRATION_TESTS=1`).
