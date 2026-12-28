# M6-03 Parts Request Creation API (`KAN-339`)

- **Module:** M6-03 (`KAN-339`, subtasks `KAN-363`–`KAN-368`) — Parts Request Creation
- **Status:** IMPLEMENTATION COMPLETE – LOCAL VERIFICATION COMPLETE – POSTGRESQL 17 VERIFICATION PENDING.
- **Baseline Dependency:** M1-04 / M1-05 approved 29-table schema (`alembic` revision `0001` — unmodified)

---

## 1. Request Creation Workflow

M6-03 enables authenticated, active **Technicians** to request one or more catalogue parts against an eligible `service_job` actively assigned to them.

1. The authenticated caller's `user_id` is resolved strictly from the verified JWT context (`CurrentUserDep`) — client-supplied technician identifiers are forbidden (`ConfigDict(extra="forbid")`).
2. The backend resolves the caller's linked `technician` record (`technician.user_id = actor.user_id`) and confirms `employment_status = 'ACTIVE'`.
3. The backend validates that the target `service_job` exists, that the technician holds an `ACTIVE` assignment in `technician_assignment`, and that `service_job.current_status` is eligible (`ASSIGNED`, `IN_PROGRESS`, or `ON_HOLD`).
4. All requested items are validated for positive decimal quantity (`> 0`, `NUMERIC(12,3)`), uniqueness of `part_id` within the request, catalogue existence, and active status (`part.is_active = TRUE`).
5. Inside one database transaction, the backend inserts the `part_request` header (`request_status = 'PENDING'`, `reviewed_by_user_id = NULL`, `reviewed_at = NULL`, `review_note = NULL`), inserts every `part_request_item` line (`approved_quantity = 0.000`, `item_status = 'PENDING'`), and appends an `audit_log` entry (`action_type = 'PART_REQUEST_CREATED'`, `commit=False`), committing once at the end.

---

## 2. Header & Item Relationships

Reuses the approved M1 baseline tables without modifying migration `0001`:

- `part_request` (`part_request_id` PK)
  - `job_id` → `service_job.job_id` (`ON DELETE RESTRICT`)
  - `requested_by_technician_id` → `technician.technician_id` (`ON DELETE RESTRICT`)
  - `reviewed_by_user_id` → `app_user.user_id` (`NULL` upon creation; populated in M6-04)
  - `request_status` ∈ `{'PENDING', 'APPROVED', 'PARTIALLY_APPROVED', 'REJECTED', 'CANCELLED'}`
  - `requested_at` (`TIMESTAMPTZ`, UTC), `reviewed_at` (`TIMESTAMPTZ | NULL`)
- `part_request_item` (`request_item_id` PK)
  - `part_request_id` → `part_request.part_request_id` (`ON DELETE RESTRICT`)
  - `part_id` → `part.part_id` (`ON DELETE RESTRICT`)
  - `UNIQUE (part_request_id, part_id)` prevents duplicate part lines within one request
  - `CHECK (requested_quantity > 0)` and `CHECK (approved_quantity BETWEEN 0 AND requested_quantity)`
  - `item_status` ∈ `{'PENDING', 'APPROVED', 'PARTIALLY_APPROVED', 'REJECTED'}`

---

## 3. API Endpoints

All endpoints live under `/api/v1/part-requests` and require `TechnicianPartsRequesterDep` (authenticated active user with `StaffRole.TECHNICIAN` and `Permission.PARTS_REQUEST_CREATE`).

| Method | Path | Status | Description |
|---|---|---|---|
| `POST` | `/api/v1/part-requests` | `201 Created` | Create a `PENDING` parts request with one or more catalogue parts for an assigned eligible job. |
| `GET` | `/api/v1/part-requests` | `200 OK` | List the authenticated technician's own parts requests (paginated, optional `job_id` and `request_status` filters; ordered `requested_at DESC, part_request_id DESC`). |
| `GET` | `/api/v1/part-requests/{part_request_id}` | `200 OK` | Retrieve full header, job summary, status, timestamps, and line items for the caller's own request. |
| `GET` | `/api/v1/part-requests/{part_request_id}/status` | `200 OK` | Retrieve lightweight status and line-item approval progress for the caller's own request. |

---

## 4. Authorization & IDOR Protection

- **API & service-layer enforcement:** Both `TechnicianPartsRequesterDep` and `PartRequestService` enforce `StaffRole.TECHNICIAN` + `Permission.PARTS_REQUEST_CREATE`. Unauthenticated callers receive `401`; `FRONT_DESK` and `MANAGER`-only accounts receive `403`.
- **Server-side identity derivation:** `requested_by_technician_id` is always derived from `actor.user_id -> technician.technician_id`. Extra fields such as `technician_id` or `requested_by_technician_id` in request bodies are rejected (`422`).
- **Job assignment check first:** On `POST /api/v1/part-requests`, active technician assignment is checked before job-status eligibility so unassigned technicians receive `403 JOB_NOT_ASSIGNED_TO_TECHNICIAN` without leaking job state.
- **Zero-leakage retrieval scoping:** `GET /api/v1/part-requests`, `GET /api/v1/part-requests/{id}`, and `GET /api/v1/part-requests/{id}/status` always filter SQL by `requested_by_technician_id = caller_technician_id`. Cross-technician detail/status requests return `404 PART_REQUEST_NOT_FOUND` (preventing UUID enumeration and IDOR).

---

## 5. Validation Rules

- **Items list:** At least 1 item, at most 100 items (`422` when empty or >100).
- **Duplicate parts:** Duplicate `part_id` values within the same request are rejected at schema, service (`422 DUPLICATE_PART_IN_REQUEST`), and database (`UNIQUE(part_request_id, part_id)`) layers.
- **Positive quantity (`KAN-367`):** `requested_quantity` must be finite, strictly `> 0`, `<= 999999999.999`, and at most 3 decimal places (`NUMERIC(12,3)`). Zero and negative values are rejected at both schema and service layers.
- **Catalogue part validation:** Every `part_id` must exist (`404 PART_NOT_FOUND`) and be active (`422 INACTIVE_PART`).
- **Job validation:** Target job must exist (`404 SERVICE_JOB_NOT_FOUND`), have an `ACTIVE` assignment for the calling technician (`403 JOB_NOT_ASSIGNED_TO_TECHNICIAN`), and be in an eligible status (`ASSIGNED`, `IN_PROGRESS`, or `ON_HOLD`; otherwise `422 JOB_NOT_ELIGIBLE_FOR_PART_REQUEST`).
- **Notes validation:** Optional item notes are trimmed, max 500 characters, and reject ASCII control characters.

---

## 6. Transaction Handling & Concurrency

- **Deadlock-free shared locking (PostgreSQL):** Within the creation transaction, rows are locked with `SELECT ... FOR SHARE` in deterministic order: `technician` → `service_job` → `technician_assignment` → `part` (ordered by `part_id ASC`). This prevents concurrent job reassignment, job closure, or part deactivation between validation and insertion.
- **Atomic rollback:** Header insertion, all item insertions, and `audit_log` persistence share one transaction. Any validation error, database constraint failure, or persistence failure triggers a full `rollback()`, leaving zero orphan headers or items.

---

## 7. Business Rules Preserved

- Uses the confirmed **single common `SHOP` stock location** architecture (no additional locations or technician custody locations introduced).
- Technicians remain strictly blocked from viewing stock balances or adjusting stock (Manager-only `Permission.STOCK_ADJUST`).
- Creating a parts request **never** decreases `stock_balance` and **never** writes `stock_movement` rows.
- Requests are always created as `PENDING` with `approved_quantity = 0.000` — no auto-approval, issuing, or M6-04+ workflow logic is included.

---

## 8. Pending PostgreSQL 17 Verification

> [!IMPORTANT]
> **PostgreSQL 17 live verification has not yet been performed.** Local automated tests ran against isolated SQLite databases (`PRAGMA foreign_keys=ON`). Live PostgreSQL 17 verification (Alembic upgrade/check, `FOR SHARE` locking, `NUMERIC(12,3)` checks, and `RUN_DB_INTEGRATION_TESTS=1` suite) must be completed in GitHub Actions CI or a Docker PostgreSQL 17 environment before merging.
