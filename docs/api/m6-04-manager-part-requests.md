# M6-04 Manager Parts Requests Review API (`KAN-340`)

- **Module:** M6-04 (`KAN-340`, subtasks `KAN-369`–`KAN-374`) — Manager Parts Requests Approval & Rejection
- **Status:** IMPLEMENTATION COMPLETE – LOCAL VERIFICATION COMPLETE – POSTGRESQL 17 VERIFICATION PENDING.
- **Baseline Dependency:** M1-04 / M1-05 approved 29-table schema (`alembic` revision `0001` — unmodified) and M6-03 Parts Request Creation (`KAN-339`).

---

## 1. Implemented Endpoints

All Manager review endpoints live under `/api/v1/part-requests` and reuse `PartsApproverDep` (`Permission.PARTS_APPROVE`, granted exclusively to `StaffRole.MANAGER`).

| Method | Path | Status | Description |
|---|---|---|---|
| `GET` | `/api/v1/part-requests/review-queue` | `200 OK` | Paginated list of parts requests for Manager review (optional `request_status`, `job_id`, and `technician_id` filters; ordered `requested_at DESC, part_request_id DESC`). |
| `GET` | `/api/v1/part-requests/review-queue/{part_request_id}` | `200 OK` | Full parts request details including job info, requesting technician info (`employee_code`, `full_name`), status, timestamps, review metadata, and all requested items. |
| `POST` | `/api/v1/part-requests/{part_request_id}/review` | `200 OK` | Atomically submit item-level `APPROVE` / `REJECT` decisions, optional `review_note`, and approved quantities for a `PENDING` parts request. |

---

## 2. Authorization Requirements (`KAN-370`)

- **Manager-only RBAC:** Enforced at both API (`PartsApproverDep` / `Permission.PARTS_APPROVE`) and service (`_require_parts_approver`) layers.
  - Unauthenticated requests → `401 AUTHENTICATION_REQUIRED`.
  - `TECHNICIAN` and `FRONT_DESK` users → `403 INSUFFICIENT_PERMISSIONS`.
- **Self-approval prevention (`BR-030`):** Even if a user holds both `MANAGER` and `TECHNICIAN` roles, they cannot review or approve their own submitted parts request (`403 SELF_APPROVAL_FORBIDDEN`).
- **Server-side reviewer identity (`KAN-373`):** `reviewed_by_user_id` is always derived from the authenticated session (`actor.user_id`) and `reviewed_at` is set server-side in UTC. Request payloads enforce `ConfigDict(extra="forbid")`, rejecting any forged `reviewed_by_user_id`, `reviewed_at`, or `request_status` fields (`422 VALIDATION_ERROR`).

---

## 3. Request & Item-Level Review Behavior (`KAN-371`, `KAN-372`)

Managers submit a decision for **every** line item on a `PENDING` request:

- **`decision = "APPROVE"`:**
  - `approved_quantity` is required, finite, strictly `> 0`, `<= requested_quantity`, and compatible with `NUMERIC(12,3)` (at most 3 decimal places; no silent rounding).
  - If `approved_quantity == requested_quantity` → item status becomes `APPROVED`.
  - If `0 < approved_quantity < requested_quantity` → item status becomes `PARTIALLY_APPROVED`.
- **`decision = "REJECT"`:**
  - `approved_quantity` must be omitted or `0` (`0.000`). Non-zero or negative quantities are rejected (`422`).
  - Item status becomes `REJECTED` with `approved_quantity = 0.000`.
- **Header status derivation (automatic, never client-supplied):**
  - All items `APPROVED` → `part_request.request_status = APPROVED`.
  - All items `REJECTED` → `part_request.request_status = REJECTED`.
  - Any partial approval or mix of approved and rejected items → `part_request.request_status = PARTIALLY_APPROVED`.
- **Review note:** Optional string up to 1,000 characters; ASCII control characters rejected; whitespace-only normalized to `NULL`.

---

## 4. Duplicate & Concurrent Review Prevention (`KAN-374`)

- Serialized with a transaction-scoped 64-bit PostgreSQL advisory lock (`pg_advisory_xact_lock(hashtextextended(lock_key, 0::bigint))`, with a per-key `threading.Lock` fallback for SQLite test runs), followed by `SELECT ... FOR UPDATE` on `part_request` and `part_request_item` (ordered by `request_item_id ASC`).
- Updates use compare-and-swap predicates (`WHERE request_status = 'PENDING' AND reviewed_by_user_id IS NULL` and `WHERE item_status = 'PENDING'`), returning `409 PART_REQUEST_ALREADY_REVIEWED` on repeated or racing review attempts.
- Header update, all item updates, and `audit_log` (`action_type = 'PART_REQUEST_REVIEWED'`, `commit=False`) execute inside a single transaction; any failure rolls back completely so no partial review state can persist.

---

## 5. Error Responses

| HTTP | Code | Condition |
|---|---|---|
| `401` | `AUTHENTICATION_REQUIRED` | Missing, invalid, expired, or revoked Bearer token. |
| `403` | `INSUFFICIENT_PERMISSIONS` | Caller lacks `Permission.PARTS_APPROVE` (Technician / Front Desk). |
| `403` | `SELF_APPROVAL_FORBIDDEN` | Reviewer is the technician who submitted the request (`BR-030`). |
| `404` | `PART_REQUEST_NOT_FOUND` | Parts request UUID does not exist. |
| `409` | `PART_REQUEST_ALREADY_REVIEWED` | Request or any item is no longer `PENDING` (duplicate/concurrent review). |
| `422` | `VALIDATION_ERROR` / `INVALID_APPROVED_QUANTITY` | Invalid numeric value, NaN/Inf, >3 decimal places, negative quantity, zero with `APPROVE`, non-zero with `REJECT`, or forged extra payload fields. |
| `422` | `APPROVED_QUANTITY_EXCEEDS_REQUESTED` | Approved quantity exceeds `requested_quantity`. |
| `422` | `DUPLICATE_REQUEST_ITEM_IN_REVIEW` | Same `request_item_id` submitted more than once. |
| `422` | `INVALID_REQUEST_ITEM_ID` | Submitted `request_item_id` does not belong to the target request. |
| `422` | `INCOMPLETE_REVIEW_DECISIONS` | One or more items on the request were omitted from the review payload. |

---

## 6. Stock Isolation & Business Rules Preserved

- Single common `SHOP` stock location preserved; no technician custody locations added.
- Reviewing, approving, partially approving, or rejecting a parts request **never** issues parts, **never** decreases `stock_balance`, and **never** inserts `stock_movement` records. Stock issuing belongs to M6-05.

---

## 7. Testing & Pending PostgreSQL 17 Verification

- Local automated unit, service, repository, concurrency, rollback, and API tests run in `backend/tests/test_part_requests_review.py` and `backend/tests/test_part_requests_review_api.py` against isolated SQLite databases (`PRAGMA foreign_keys=ON`).
- **PostgreSQL 17 live verification is PENDING:** live PostgreSQL 17 `FOR UPDATE` locking, `pg_advisory_xact_lock(hashtextextended(...))`, `alembic upgrade head` / `alembic check`, and `RUN_DB_INTEGRATION_TESTS=1` integration tests must run in GitHub Actions CI or a local Docker PostgreSQL 17 environment before merging PR #16.
