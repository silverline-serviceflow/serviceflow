# Technician Profile Management API Contract (`M5-01` / `KAN-283`)

All endpoints live under `/api/v1/technicians`, require a valid staff Bearer JWT holding the `MANAGER` role (`ManagerUserDep`), and reuse the approved `technician` table in `app/models/domain.py` linked to `app_user` (`user_id` unique FK).

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/technicians` | `MANAGER` | `201` | Create a technician profile linked to an active `TECHNICIAN`-role staff user (`employee_code` auto-generated as `TECH-XXXX` when omitted). |
| `GET` | `/api/v1/technicians` | `MANAGER` | `200` | Paginated list supporting `page`, `page_size`, `sort_by` (`employee_code`, `employment_status`, `joined_at`, `full_name`), `sort_order`, `employment_status`, and `search`. |
| `GET` | `/api/v1/technicians/{technician_id}` | `MANAGER` | `200` | Retrieve a single technician profile with safe linked staff fields. |
| `PATCH` | `/api/v1/technicians/{technician_id}` | `MANAGER` | `200` | Update `employee_code`, `employment_status` (`ACTIVE`, `INACTIVE`, `ON_LEAVE`), or `joined_at` (may be set to `null` to clear). |

## Error Codes

- `401 AUTHENTICATION_REQUIRED` — missing/invalid/expired/revoked Bearer token.
- `403 INSUFFICIENT_ROLE` — caller does not hold `MANAGER`.
- `404 USER_NOT_FOUND` — `user_id` does not match any `app_user`.
- `404 TECHNICIAN_NOT_FOUND` — `technician_id` does not exist.
- `409 DUPLICATE_TECHNICIAN_PROFILE` — `user_id` already has a technician profile.
- `409 DUPLICATE_EMPLOYEE_CODE` — `employee_code` already exists (case-insensitive).
- `422 INACTIVE_STAFF_USER` — linked `app_user` is inactive.
- `422 USER_MISSING_TECHNICIAN_ROLE` — linked `app_user` lacks the `TECHNICIAN` role.
- `422 EMPTY_UPDATE` — `PATCH` body specifies no fields.
- `422 VALIDATION_ERROR` — invalid `employee_code` format or `employment_status`.
