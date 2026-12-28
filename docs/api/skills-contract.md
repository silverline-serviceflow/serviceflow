# Technician Skills API Contract (`M5-02` / `KAN-284`)

All endpoints require a valid staff Bearer JWT holding the `MANAGER` role (`ManagerUserDep`) and map directly to the approved `skill` and `technician_skill` tables in `app/models/domain.py` with no schema or Alembic migration changes.

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/skills` | `MANAGER` | `201` | Create a skill catalogue entry (case-insensitive unique `skill_name`). |
| `GET` | `/api/v1/skills` | `MANAGER` | `200` | Paginated list supporting `page`, `page_size`, `sort_by=skill_name`, `sort_order`, and `search`. |
| `GET` | `/api/v1/skills/{skill_id}` | `MANAGER` | `200` | Retrieve a single skill. |
| `PATCH` | `/api/v1/skills/{skill_id}` | `MANAGER` | `200` | Update `skill_name` or `description` (nullable). |
| `GET` | `/api/v1/skills/{skill_id}/technicians` | `MANAGER` | `200` | List technicians holding a skill (`active_only=true` by default) for assignment suitability checks. |
| `POST` | `/api/v1/technicians/{technician_id}/skills` | `MANAGER` | `201` | Associate a skill with a technician (`BEGINNER`, `INTERMEDIATE`, `ADVANCED`, `EXPERT`). |
| `GET` | `/api/v1/technicians/{technician_id}/skills` | `MANAGER` | `200` | List all skills assigned to a technician. |
| `PATCH` | `/api/v1/technicians/{technician_id}/skills/{skill_id}` | `MANAGER` | `200` | Update proficiency level for an existing association. |
| `DELETE` | `/api/v1/technicians/{technician_id}/skills/{skill_id}` | `MANAGER` | `204` | Remove a skill association. |

## Error Codes

- `401 AUTHENTICATION_REQUIRED` / `403 INSUFFICIENT_ROLE`
- `404 SKILL_NOT_FOUND` / `404 TECHNICIAN_NOT_FOUND` / `404 TECHNICIAN_SKILL_NOT_FOUND`
- `409 DUPLICATE_SKILL_NAME` / `409 DUPLICATE_TECHNICIAN_SKILL`
- `422 EMPTY_UPDATE` / `422 INVALID_SKILL_NAME` / `422 VALIDATION_ERROR`
