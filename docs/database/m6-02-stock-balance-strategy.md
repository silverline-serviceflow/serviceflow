# M6-02 Stock Balance Update & M1 Integration Strategy (`KAN-362`)

- **Module:** M6-02 (`KAN-338`) — Stock Locations and Stock Balance Management
- Status: IMPLEMENTATION COMPLETE – LOCAL VERIFICATION COMPLETE – POSTGRESQL 17 VERIFICATION PENDING.
- **Baseline Dependency:** M1-04 / M1-05 approved 29-table schema (`alembic` revision `0001` — unmodified)

---

## 0. Verification Status & Pending PostgreSQL 17 Checks

> [!IMPORTANT]
> **PostgreSQL 17 live verification has not yet been performed.** Local automated tests were executed against isolated SQLite databases (`PRAGMA foreign_keys=ON`). PostgreSQL 17 verification must be completed in GitHub Actions CI or a local Docker PostgreSQL 17 environment before merging.

**Pending PostgreSQL 17 verification checks:**
- [ ] **Alembic upgrade and migration verification** (`alembic upgrade head`, rollback test `alembic downgrade base` + `alembic upgrade head` on a disposable PostgreSQL 17 database).
- [ ] **Alembic check** (`alembic check` confirming zero metadata drift against revision `0001`).
- [ ] **Database seed execution and idempotency** (`python -m app.db.seed` executed repeatedly without altering existing role IDs or user assignments).
- [ ] **PostgreSQL 17 integration tests** (`RUN_DB_INTEGRATION_TESTS=1 python -m pytest -v`).
- [ ] **PostgreSQL transaction, locking and concurrency verification** (`SELECT ... FOR SHARE` on `part` and `stock_location`, `SELECT ... FOR UPDATE` on `stock_balance`, 64-bit `pg_advisory_xact_lock(hashtextextended(...))`, `psycopg` constraint error mapping, and `JSONB`/`INET` atomic `audit_log` writes under live PostgreSQL 17).

---

## 1. Confirmed Business Rules Applied in M6-02

1. **Single Common Stock Location (`SHOP`):**
   - Silverline operates with **one** common `SHOP` stock location (`location_type = 'SHOP'`, `technician_id = NULL`).
   - Separate `TECHNICIAN_CUSTODY` stock locations are not created or managed in M6-02.
   - Creating a second shop location is rejected (`409 SHOP_LOCATION_ALREADY_EXISTS`), serialized on PostgreSQL via `pg_advisory_xact_lock`.
   - The single common `SHOP` stock location must **never** be deactivated (`PATCH /api/v1/stock-locations/{stock_location_id}` rejects `is_active = false` with `422 COMMON_STOCK_LOCATION_CANNOT_BE_DEACTIVATED` regardless of current stock balance, whether zero or positive).
2. **Manager-Only Stock Access (API + Service Layers):**
   - Stock locations, stock balances, opening-stock entry, stock adjustments, and adjustment ledger history are restricted exclusively to `MANAGER` via existing `Permission.STOCK_ADJUST` (`StockAdjusterDep` at the router layer and `_require_stock_manager` at the service layer).
   - `TECHNICIAN` and `FRONT_DESK` users receive `403 Forbidden` on all M6-02 read and write operations. Technicians interact with inventory solely through the parts-request workflow (M6-03+).
3. **Opening Stock Required Before Adjustments:**
   - `POST /api/v1/stock-balances/opening-stock` initializes a `(part_id, stock_location_id)` balance once (`409 DUPLICATE_OPENING_STOCK` on duplicates) and requires both an active part and the active common `SHOP` location.
   - `POST /api/v1/stock-adjustments` never auto-creates a missing `stock_balance` row; attempting an adjustment without an existing opening balance returns `422 OPENING_STOCK_REQUIRED`.
   - Adjustments require an active common `SHOP` location; `INCREASE` also requires an active part (`DECREASE` write-offs remain permitted on inactive parts while stock remains).

---

## 2. Reused M1 Baseline Tables & Compatibility

M6-02 reuses `part`, `stock_location`, `stock_balance`, `stock_movement`, and `audit_log` from revision `0001` with **zero schema modifications**:

- `stock_location`: `location_type = 'SHOP'` and `technician_id IS NULL` satisfies `ck_stock_location_location_type` and `ck_stock_location_location_consistency` cleanly. The existing `uq_active_technician_custody_location` partial unique index remains compatible and unaffected.
- `stock_balance`: composite PK `pk_stock_balance (part_id, stock_location_id)`, `NUMERIC(12, 3)`, and `ck_stock_balance_quantity_on_hand (quantity_on_hand >= 0)` enforce uniqueness and non-negativity.
- `stock_movement`: append-only ledger (`RECEIPT` for opening stock, `ADJUSTMENT` for controlled increases/decreases), `quantity > 0`, directional `from_location_id` / `to_location_id` checks.
- `audit_log`: flushed inside the same SQLAlchemy transaction (`commit=False`) as the stock mutation so `stock_balance`, `stock_movement`, and `audit_log` commit or roll back atomically.

---

## 3. Authoritative Transactional Stock Balance Update Protocol

1. **No direct balance edits:** There is no `PUT`/`PATCH` endpoint modifying `stock_balance.quantity_on_hand` directly.
2. **Deadlock-free lock acquisition order (within a single transaction):**
   1. `part` (`SELECT ... FOR SHARE`) — prevents concurrent part deactivation (`TOCTOU`) during opening stock or `INCREASE` adjustments while allowing concurrent reads/stock operations.
   2. `stock_location` (`SELECT ... FOR SHARE`) — verifies active `SHOP` location inside the transaction.
   3. `stock_balance` (`SELECT ... FOR UPDATE`) — serializes balance mutations for the `(part_id, stock_location_id)` pair; supplemented with compare-and-swap (`quantity_on_hand == previous_qty` + `rowcount == 1`).
   4. Transaction-scoped 64-bit PostgreSQL advisory lock (`pg_advisory_xact_lock(hashtextextended(key, 0::bigint))`) for single-shop creation and `reference_code` deduplication (with per-key `threading.Lock` emulation on SQLite in local tests).
3. **Atomic transaction sequence:**
   - **Opening stock:** Lock `part` (`FOR SHARE`) & `stock_location` (`FOR SHARE`) -> lock/check `stock_balance` (`FOR UPDATE`) and `stock_movement` -> insert `stock_balance` + `stock_movement (RECEIPT)` -> `flush()` -> reload `balance` snapshot **before** `commit()` -> flush `audit_log` (`commit=False`) -> single `commit()` (full `rollback()` on any error).
   - **Stock adjustment:** Lock `part` (`FOR SHARE`) & `stock_location` (`FOR SHARE`) -> lock existing `stock_balance` row (`FOR UPDATE`) -> reject if missing (`422 OPENING_STOCK_REQUIRED`) -> acquire 64-bit advisory lock on `reference_code` (when supplied) and check case-insensitive wildcard-escaped `[ref:<code_lower>]%` -> validate `quantity_on_hand >= 0` and `<= 999999999.999` -> compare-and-swap update `stock_balance` + insert `stock_movement (ADJUSTMENT)` -> `flush()` -> reload `balance` snapshot **before** `commit()` -> flush `audit_log` (`commit=False`) -> single `commit()`.
4. **Reference-code forging protection & current limitation:** Adjustment `reason` values starting with `[REF:` (case-insensitive) are rejected at both Pydantic schema and service layers, and `LIKE` wildcards in `reference_code` are escaped. Because `stock_movement.reference_note` is an unindexed `TEXT` column in the frozen `0001` baseline, duplicate `reference_code` lookup currently performs a sequential scan; a dedicated indexed `reference_code` column is tracked in Section 4 below for a future M1 migration.
5. **Reconciliation invariant:**
   ```sql
   quantity_on_hand = COALESCE(SUM(quantity) FILTER (WHERE to_location_id = :loc_id), 0)
                    - COALESCE(SUM(quantity) FILTER (WHERE from_location_id = :loc_id), 0)
   ```

---

## 4. Future M1 Database Migration Improvements (Coordinated Later)

Because the approved `0001` baseline is intentionally kept unmodified in M6-02, coordinate the following enhancements with M1 in a future post-`0001` Alembic migration:

1. **Dedicated `reference_code` column on `stock_movement`:**
   - Add nullable `reference_code VARCHAR(100)` with partial unique index `uq_stock_movement_adjustment_reference_code` (`WHERE movement_type = 'ADJUSTMENT' AND reference_code IS NOT NULL`) to replace `[REF:...]` prefix matching and advisory locks with an indexed DB constraint.
2. **Case-insensitive unique index on `stock_location.location_name` (and/or single-shop constraint):**
   - Add `CREATE UNIQUE INDEX uq_stock_location_name_ci ON stock_location (lower(location_name))` and, if M1 wants DB-enforced single-shop cardinality, a partial unique index `ON stock_location (location_type) WHERE location_type = 'SHOP'`.
3. **M1-07 Triggers & M1-08 Stored Procedures:**
   - Keep a single authoritative updater for `stock_balance` when M1 introduces DB triggers/procedures so balances are never double-updated. Recommended: triggers enforce `stock_movement` append-only immutability, or `SqlAlchemyStockBalanceRepository` delegates directly to M1's stored procedures without changing service/API contracts.
4. **M6-05 / M6-08 Downstream Schema Coordination (`part_issue`):**
   - Note for M1/M6-05: In baseline `0001`, `part_issue` has `ck_part_issue_source_location_id (source_location_id <> destination_location_id)` and `stock_movement` has `ck_stock_movement_location_consistency (from_location_id <> to_location_id)`. Because the business confirmed a single common `SHOP` location without `TECHNICIAN_CUSTODY` locations, M1 and M6 should align how `part_issue` records `destination_location_id` before M6-05 begins.
5. **M1-09 Reporting View (`vw_stock_by_location`):**
   - Align `vw_stock_by_location` columns with `StockBalanceResponse`.
