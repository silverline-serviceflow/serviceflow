# Warranties API Contract (`M5-08` / `KAN-324`)

Maps directly to the approved `warranty` table in `app/models/domain.py` with no schema or Alembic migration changes.

- **Authorization:** All endpoints require `Permission.WARRANTIES_MANAGE` (`MANAGER` or `FRONT_DESK`). `TECHNICIAN` receives `403 INSUFFICIENT_PERMISSIONS`.
- **Job closure independence:** Warranties are optional and may be registered **before or after** job closure (`COMPLETED` or `CLOSED`). Cancelled jobs cannot receive warranties (`422 INVALID_JOB_STATUS`).
- **Target rule:** At least one of `device_id` or `service_job_id` must be supplied (`422 WARRANTY_TARGET_REQUIRED`).
- **Lifecycle:** New warranties start `ACTIVE`. Allowed transitions: `ACTIVE -> {CLAIMED, EXPIRED, VOID}`. Terminal warranties cannot be modified (`422 INVALID_WARRANTY_STATUS`). Dates must satisfy `warranty_end >= warranty_start`.

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/warranties` | `MANAGER`, `FRONT_DESK` | `201` | Register a device/repair/service warranty. |
| `GET` | `/api/v1/warranties` | `MANAGER`, `FRONT_DESK` | `200` | List warranties with optional filters. |
| `GET` | `/api/v1/warranties/{warranty_id}` | `MANAGER`, `FRONT_DESK` | `200` | Retrieve one warranty. |
| `GET` | `/api/v1/warranties/{warranty_id}/check` | `MANAGER`, `FRONT_DESK` | `200` | Check validity on `on_date` (defaults to today UTC). |
| `PATCH` | `/api/v1/warranties/{warranty_id}` | `MANAGER`, `FRONT_DESK` | `200` | Update dates, terms, or status on an `ACTIVE` warranty. |
| `GET` | `/api/v1/service-jobs/{job_id}/warranties` | `MANAGER`, `FRONT_DESK` | `200` | List warranties linked to a service job. |
| `GET` | `/api/v1/devices/{device_id}/warranties` | `MANAGER`, `FRONT_DESK` | `200` | List warranties linked to a device. |
