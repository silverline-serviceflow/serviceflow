# Silverline ServiceFlow – Backend

Python FastAPI + Pydantic v2 + SQLAlchemy 2.x + Psycopg 3 + Alembic foundation.

## Prerequisites

- Python 3.11+
- PostgreSQL 17 (running via the team's separate Docker Compose environment)

## Setup

### Windows PowerShell

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

### Bash (macOS / Linux / Git Bash)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
cp .env.example .env
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Backend runs at `http://localhost:8000` (OpenAPI docs at `http://localhost:8000/docs` in `development`/`test`).

## Environment Variables

| Variable | Example | Purpose |
| --- | --- | --- |
| `APP_NAME` | `Silverline ServiceFlow API` | API title shown in metadata & OpenAPI |
| `APP_ENV` | `development` | Environment label (`development`, `staging`, `production`, `test`) |
| `DEBUG` | `true` | Enables FastAPI debug flag and defaults logging to `DEBUG` (must be `false` in `production`) |
| `LOG_LEVEL` | `DEBUG` | Optional log level override (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `LOG_FORMAT` | `text` | Optional log format (`text` or `json`; defaults to `text` in `development`/`test` and `json` in `staging`/`production`) |
| `ENABLE_DOCS` | `true` | Optional OpenAPI/Swagger/ReDoc toggle (defaults to `true` in `development`/`test`, `false` in `staging`/`production`; cannot be `true` in `production`) |
| `DATABASE_URL` | `postgresql+psycopg://silverline_app:change_me@localhost:5432/silverline` | PostgreSQL connection string (`postgresql://` is automatically normalized to `postgresql+psycopg://` for Psycopg 3) |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Allowed browser origins (`http`/`https` `scheme://host[:port]` only; rejects wildcards, credentials, invalid ports, paths, queries, and fragments) |

### Production Configuration Guardrails

When `APP_ENV=production`, startup validation fails fast unless:

- `DEBUG=false`
- `ENABLE_DOCS` is not `true` (OpenAPI `/docs`, `/redoc`, and `/openapi.json` are disabled)
- `DATABASE_URL` includes a non-placeholder password (not empty or `change_me`)
- All `CORS_ORIGINS` entries use `https://` and do not target `localhost` / `127.0.0.1` / `::1`

Do not commit `.env`.

## Initial Endpoints

- `GET /health/live` — Liveness probe (no database required)
- `GET /health/ready` — Readiness probe (`SELECT 1` against PostgreSQL; HTTP 503 if unavailable)
- `GET /api/v1/` — API identification metadata

## Observability, OpenAPI & Error Contract

- **Request tracing (`X-Request-ID`):** Every HTTP response (including errors and CORS preflight responses) carries an `X-Request-ID` header. Safe incoming `X-Request-ID` headers (`[A-Za-z0-9._-]`, max 128 chars) are propagated; missing or unsafe values are replaced with a generated UUID4. `X-Request-ID` is allowed and exposed via CORS.
- **Structured logging:** Logs include `request_id` correlation and structured HTTP metadata (`method`, `path`, `status_code`, `duration_ms`), using human-readable text in `development`/`test` and single-line JSON in `staging`/`production`. Unhandled HTTP 500 errors emit a single error log containing the traceback and `request_id`.
- **Standard error responses:** Application and HTTP errors preserve response headers (such as `Allow` or `WWW-Authenticate`) and follow the contract:
  ```json
  {
    "detail": "Error message",
    "code": "ERROR_CODE"
  }
  ```
  Validation errors (`HTTP 422`) return `"code": "VALIDATION_ERROR"` with an `"errors"` list sanitized to `{"loc", "msg", "type"}` only (stripping raw user `input`, internal `ctx`, and documentation URLs).

## Database & Alembic Governance

- SQLAlchemy declarative `Base` lives in `app/db/base.py`.
- Request-scoped sessions live in `app/db/session.py` (`get_db_session`).
- Alembic is configured in `alembic.ini` and `alembic/env.py` to use `Base.metadata` and `Settings.database_url`.
- **No business tables or migrations** are included in this initialization. Coordinate the initial schema baseline with the team leader.

## Quality & Testing Commands

```powershell
pytest
ruff check .
ruff format --check .
```

The health test suite mocks database connectivity for `/health/ready`, so `pytest` runs without requiring PostgreSQL.
