# Technician Availability API Contract (`M5-03` / `KAN-285`)

All endpoints live under `/api/v1/technicians/{technician_id}/availability`, require a valid staff Bearer JWT holding the `MANAGER` role (`ManagerUserDep`), and map directly to the approved `technician_availability` table in `app/models/domain.py` with no schema or Alembic migration changes.

- **Day-of-week numbering:** `0 = Monday ... 6 = Sunday` (matches Python `date.weekday()`).
- **Unavailable days:** Any date/time without a covering active availability window is treated as unavailable.
- **Overlap policy:** Overlapping windows for the same technician, day, and effective date range are rejected with `409 OVERLAPPING_AVAILABILITY` (back-to-back shifts such as `09:00–12:00` and `12:00–17:00` are allowed).
- **Concurrency safety:** Overlap checks and writes execute atomically per technician — `SqlAlchemyAvailabilityRepository` locks the parent `technician` row with `SELECT ... FOR UPDATE` inside the same database transaction before re-checking existing windows and inserting/updating (rolling back on conflict), and `InMemoryAvailabilityRepository` performs check-and-write under a single lock.

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/technicians/{technician_id}/availability` | `MANAGER` | `201` | Create a non-overlapping regular availability window. |
| `GET` | `/api/v1/technicians/{technician_id}/availability` | `MANAGER` | `200` | List availability windows (optional `day_of_week`, `active_on` filters). |
| `GET` | `/api/v1/technicians/{technician_id}/availability/check` | `MANAGER` | `200` | Check availability for `target_date`, `start_time`, `end_time` (supports back-to-back windows). |
| `GET` | `/api/v1/technicians/{technician_id}/availability/{availability_id}` | `MANAGER` | `200` | Retrieve a single availability window. |
| `PATCH` | `/api/v1/technicians/{technician_id}/availability/{availability_id}` | `MANAGER` | `200` | Partially update a window (`effective_to: null` clears end date) with overlap re-validation. |
| `DELETE` | `/api/v1/technicians/{technician_id}/availability/{availability_id}` | `MANAGER` | `204` | Delete an availability window. |
