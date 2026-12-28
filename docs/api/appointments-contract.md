# Field-Service Appointments API Contract (`M5-05` / `KAN-287`)

Maps directly to the approved `appointment` table in `app/models/domain.py` with no schema or Alembic migration changes.

- **Authorization:** Mutations (`POST`, `PATCH`) require `MANAGER` (`JobAssignerDep` / `Permission.JOBS_ASSIGN`). Reads (`GET`) allow `MANAGER` and `FRONT_DESK`.
- **Conflict & concurrency protection:** Overlapping active visits (`visit_status NOT IN ('CANCELLED', 'MISSED')`) for the same technician are rejected with `409 APPOINTMENT_CONFLICT`. In PostgreSQL, `SqlAlchemyAppointmentRepository` locks the technician row(s) with `SELECT ... FROM technician WHERE technician_id = :id FOR UPDATE` (in deterministic UUID order on technician change) inside the same transaction before checking overlaps and writing; `InMemoryAppointmentRepository` performs check-and-write under a single `threading.Lock`. Back-to-back visits are allowed.
- **Availability enforcement:** Optional `enforce_availability: true` validates the scheduled interval against the technician's active `technician_availability` windows (`422 TECHNICIAN_UNAVAILABLE` if uncovered).
- **Status lifecycle:** `SCHEDULED -> {CONFIRMED, IN_PROGRESS, CANCELLED, MISSED}`, `CONFIRMED -> {IN_PROGRESS, CANCELLED, MISSED}`, `IN_PROGRESS -> {COMPLETED, CANCELLED}`. Terminal states (`COMPLETED`, `CANCELLED`, `MISSED`) cannot be modified.

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/appointments` | `MANAGER` | `201` | Schedule a conflict-free appointment. |
| `GET` | `/api/v1/appointments` | `MANAGER`, `FRONT_DESK` | `200` | List appointments with optional job/technician/status/date filters. |
| `GET` | `/api/v1/appointments/{appointment_id}` | `MANAGER`, `FRONT_DESK` | `200` | Retrieve a single appointment. |
| `PATCH` | `/api/v1/appointments/{appointment_id}` | `MANAGER` | `200` | Reschedule, confirm, transition status, or update notes. |
| `GET` | `/api/v1/technicians/{technician_id}/appointments` | `MANAGER`, `FRONT_DESK` | `200` | List appointments for a technician profile. |
