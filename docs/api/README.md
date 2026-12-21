# API Documentation

- Base URL (local): `http://localhost:8000`
- Versioned prefix: `/api/v1`
- Interactive OpenAPI docs (development): `http://localhost:8000/docs`

## Initial Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health/live` | Liveness probe (does not require database) |
| `GET` | `/health/ready` | Readiness probe (verifies PostgreSQL connectivity) |
| `GET` | `/api/v1/` | API identification metadata |

## Conventions

- JSON request/response bodies validated with Pydantic v2.
- Centralized error handling prevents exposing stack traces or internal DB details.
- Frontend accesses the backend exclusively through `frontend/src/services/api-client.ts`.
