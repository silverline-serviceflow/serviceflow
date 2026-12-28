# Payments API Contract (`M5-07` / `KAN-323`)

Maps directly to the approved `payment` table in `app/models/domain.py` with no schema or Alembic migration changes.

## Integration Helpers for `M4-07` (Job Closure)
Import from `app.repositories.payments`:
- `get_completed_payment_total(db: Session, job_id: UUID) -> Decimal` — sums only `COMPLETED` payments for `job_id` (`0.00` when none), excluding `PENDING`, `FAILED`, `REFUNDED`, and `VOID`.
- `is_job_fully_paid(db: Session, job_id: UUID, final_cost: Decimal | None) -> bool` — returns `True` when `final_cost == 0` (free / warranty jobs) or `COMPLETED` payments are `>= final_cost`.

## Business Rules
- **Partial payments:** Multiple `COMPLETED` payment rows for the same `job_id` sum toward `service_job.final_cost`.
- **Overpayment guard:** When `final_cost` is set, recording or completing a payment that would push `COMPLETED` total above `final_cost` is rejected with `422 PAYMENT_EXCEEDS_FINAL_COST` (row-locked via `SELECT ... FROM service_job WHERE job_id = :id FOR UPDATE`).
- **Ledger integrity:** Payments cannot be deleted. Lifecycle transitions: `PENDING -> {COMPLETED, FAILED, VOID}`, `COMPLETED -> {REFUNDED, VOID}`.
- **Authorization:** Mutations require `payments:record` (`MANAGER` or `FRONT_DESK`); reads require `payments:view` (`MANAGER` or `FRONT_DESK`). `TECHNICIAN` receives `403`.

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/payments` | `MANAGER`, `FRONT_DESK` | `201` | Record a full or partial payment. |
| `GET` | `/api/v1/payments` | `MANAGER`, `FRONT_DESK` | `200` | List payments with optional filters. |
| `GET` | `/api/v1/payments/{payment_id}` | `MANAGER`, `FRONT_DESK` | `200` | Retrieve one payment. |
| `PATCH` | `/api/v1/payments/{payment_id}/status` | `MANAGER`, `FRONT_DESK` | `200` | Transition payment status. |
| `GET` | `/api/v1/service-jobs/{job_id}/payments` | `MANAGER`, `FRONT_DESK` | `200` | List all payments for a job. |
| `GET` | `/api/v1/service-jobs/{job_id}/payment-summary` | `MANAGER`, `FRONT_DESK` | `200` | Return `final_cost`, `total_completed_paid`, `remaining_balance`, `is_fully_paid`. |
