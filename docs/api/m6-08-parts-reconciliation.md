# M6-08 Outstanding Custody & Parts Reconciliation API

- **Module:** M6-08 — Technician Outstanding Custody Calculation, Discrepancy Reconciliation & Job-Closure Gate
- **Database Schema:** Reuses existing `part_issue`, `part_issue_item`, `part_consumption`, `part_return`, `part_return_item`, `stock_movement`, `service_job`, `technician`, `technician_assignment`, and `audit_log` tables from approved baseline `0001` and M6-05 revision `0003`. **No additional migration required.**

---

## 1. Implemented Endpoints

All endpoints live under `/api/v1/parts-reconciliation` and reuse existing RBAC permissions (`Permission.PARTS_CONSUMPTION_VIEW` + `Permission.PARTS_RETURN_VIEW` for role-scoped reads; `Permission.STOCK_ADJUST` for Manager-only discrepancy adjustments).

| Method | Path | Permission | Status | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/parts-reconciliation/items` | `parts_consumption:view` + `parts_return:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Paginated issued-item reconciliation totals (`issued`, `consumed`, `returned`, `adjusted`, `outstanding`, `is_reconciled`) with `unresolved_only`, `technician_id`, `job_id`, `part_issue_id`, and `part_id` filters. |
| `GET` | `/api/v1/parts-reconciliation/items/{issue_item_id}` | `parts_consumption:view` + `parts_return:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Full traceable reconciliation breakdown for one issued line item including every linked `part_consumption`, `part_return_item`, and discrepancy adjustment `stock_movement`. |
| `GET` | `/api/v1/parts-reconciliation/technicians/custody` | `parts_consumption:view` + `parts_return:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Per-technician outstanding custody report summarizing unresolved lines, issue batches, and totals (optional `technician_id`, `unresolved_only=true`). |
| `GET` | `/api/v1/parts-reconciliation/issues/unresolved` | `parts_consumption:view` + `parts_return:view` (`TECHNICIAN` own / `MANAGER` all) | `200 OK` | Paginated list of `part_issue` batches that still hold unresolved outstanding quantities. |
| `POST` | `/api/v1/parts-reconciliation/discrepancies` | `stock:adjust` (`MANAGER` only) | `201 Created` | Atomically record an approved, auditable loss/damage/adjustment write-off against unresolved custody without modifying usable `SHOP` stock balance. |
| `GET` | `/api/v1/parts-reconciliation/jobs/{job_id}/closure-check` | `parts_consumption:view` + `parts_return:view` (`TECHNICIAN` assigned/own / `MANAGER` all) | `200 OK` | Evaluate whether a service job satisfies the mandatory parts reconciliation gate prior to job closure. |

---

## 2. Outstanding Calculation & Traceability Formula

For every `part_issue_item`:

```text
outstanding_quantity = issued_quantity
                     - SUM(part_consumption.consumed_quantity)
                     - SUM(part_return_item.returned_quantity)
                     - SUM(discrepancy stock_movement.quantity)
```

- **Derived from source transactions:** Never stored as an editable number; every figure traces directly to `part_issue_item`, `part_consumption`, `part_return_item`, and Manager-authorized discrepancy `stock_movement` rows (`issue_item_id IS NOT NULL AND consumption_id IS NULL AND return_item_id IS NULL AND movement_type IN ('ADJUSTMENT', 'DAMAGE')`).
- **No negative outstanding quantities:** M6-06 (`part_consumptions`), M6-07 (`part_returns`), and M6-08 (`parts_reconciliation`) all lock `part_issue_item` `FOR UPDATE` and enforce `qty <= issued - consumed - returned - adjusted`, preventing negative custody even under concurrent M6-06/M6-07/M6-08 requests.
- **Unresolved custody remains visible:** Items remain flagged (`is_reconciled = false`) in `/items?unresolved_only=true`, `/technicians/custody`, `/issues/unresolved`, and `/jobs/{job_id}/closure-check` until `outstanding_quantity == 0.000`.

---

## 3. Manager-Authorized Discrepancy Adjustments (`POST /discrepancies`)

- **Authorization:** Restricted exclusively to active `MANAGER` users via `StockAdjusterDep` (`Permission.STOCK_ADJUST`); `TECHNICIAN` and `FRONT_DESK` receive `403`, unauthenticated receives `401`.
- **Single-SHOP stock preservation:** Because `SHOP` `stock_balance` was already deducted when parts were issued in M6-05, discrepancy write-offs (`LOST`, `DAMAGED_WRITE_OFF`, `OTHER_ADJUSTMENT`) **never** double-deduct and **never** restock `SHOP` `stock_balance`.
- **Ledger & audit trail:** Atomically writes an append-only `stock_movement` (`DAMAGE` for `DAMAGED_WRITE_OFF`, `ADJUSTMENT` for `LOST`/`OTHER_ADJUSTMENT`, `from_location_id = SHOP`, `to_location_id = NULL`, `issue_item_id`, `related_job_id`, `performed_by_user_id = manager.user_id`) and a `PART_RECONCILIATION_ADJUSTED` `audit_log` row in one transaction.
- **Validation:** `ConfigDict(extra="forbid")`; `adjustment_quantity` uses `Decimal` `NUMERIC(12,3)` (`> 0`, `<= 999999999.999`, max 3 decimal places, non-boolean); `reason` requires 5–500 non-control characters (rejecting reserved `[REF:`/`[RECON:` prefixes); optional `reference_code` provides retry idempotency (`409 DUPLICATE_RECONCILIATION_ADJUSTMENT`).

---

## 4. M4 Job Closure Coordination Gate

`PartsReconciliationService.assert_job_reconciled_for_closure(job_id=...)` provides the authoritative reusable closure gate for M4 job completion/closure workflows:

1. Locks `service_job` (`FOR SHARE`) and all `part_issue_item` rows for the job (`FOR UPDATE`, ordered by `issue_item_id ASC`) on PostgreSQL 17.
2. Evaluates live outstanding custody across all issue lines for the job.
3. Raises `409 Conflict` (`code="JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS"`) if any issued item has `outstanding_quantity > 0`.
4. Returns `JobClosureReconciliationRecord` (`can_close_job = True`) when all issued parts are reconciled or when no parts were issued to the job.

---

## 5. Error Responses

| HTTP | Code | Condition |
|---|---|---|
| `401` | `AUTHENTICATION_REQUIRED` | Missing, invalid, expired, or revoked Bearer token. |
| `403` | `INSUFFICIENT_PERMISSIONS` / `ACCOUNT_INACTIVE` / `TECHNICIAN_PROFILE_REQUIRED` | Caller lacks required role/permission or active profile. |
| `403` | `CROSS_TECHNICIAN_ACCESS_FORBIDDEN` | Non-Manager Technician queries another technician's `technician_id`. |
| `404` | `ISSUE_ITEM_NOT_FOUND` / `SERVICE_JOB_NOT_FOUND` | Missing resource (or cross-technician read IDOR). |
| `409` | `NO_OUTSTANDING_QUANTITY` | Issue line already has `0.000` outstanding custody. |
| `409` | `DUPLICATE_RECONCILIATION_ADJUSTMENT` | Duplicate `reference_code` for the same `issue_item_id`. |
| `409` | `JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS` | Job closure gate blocked due to unresolved custody (`assert_job_reconciled_for_closure`). |
| `422` | `ADJUSTMENT_QUANTITY_EXCEEDS_OUTSTANDING` | Adjustment quantity exceeds current outstanding custody. |
| `422` | `VALIDATION_ERROR` / `INVALID_ADJUSTMENT_QUANTITY` / `INVALID_DISCREPANCY_REASON` | Invalid payload, quantity precision, reason, or forged fields. |
