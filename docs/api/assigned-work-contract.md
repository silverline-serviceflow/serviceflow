# Technician Assigned Work & Visit Outcomes API Contract (`M5-06` / `KAN-288`)

Strictly self-scoped endpoints for the authenticated `TECHNICIAN`, resolving the caller's `technician_id` exclusively from the Bearer JWT (`app_user.user_id`). Maps directly to approved `technician_assignment`, `service_job`, and `appointment` tables with no schema or Alembic migration changes.

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `GET` | `/api/v1/me/assigned-jobs` | `TECHNICIAN` (`assigned_work:view`) | `200` | List caller's assigned jobs (defaults to `assignment_status=ACTIVE`; optional `job_status`). |
| `GET` | `/api/v1/me/appointments` | `TECHNICIAN` (`assigned_work:view`) | `200` | List caller's scheduled field visits (optional `visit_status` filter). |
| `POST` | `/api/v1/appointments/{appointment_id}/outcome` | `TECHNICIAN` (`visit_outcome:record`) | `200` | Log outcome (`IN_PROGRESS`, `COMPLETED`, `MISSED`), `actual_start`/`actual_end`, and `outcome_notes` for caller's own visit. |

## Security & Integrity Rules
- Non-owners receive `403 VISIT_NOT_ASSIGNED`.
- `MANAGER` and `FRONT_DESK` receive `403 INSUFFICIENT_PERMISSIONS` (unless the user also holds `TECHNICIAN`).
- Outcome transitions: `SCHEDULED`/`CONFIRMED` -> `{IN_PROGRESS, COMPLETED, MISSED}`, `IN_PROGRESS` -> `{COMPLETED}`. Terminal states reject updates with `422 INVALID_VISIT_STATUS`.
- `actual_end` requires `actual_start` and must be `>= actual_start` (`422 INVALID_ACTUAL_TIME_RANGE`).
- PostgreSQL locks the `appointment` row with `SELECT ... FOR UPDATE` before updating and writes an audit log entry (`VISIT_OUTCOME_RECORDED`).
