# Silverline ServiceFlow – Backend

Python FastAPI + Pydantic v2 + SQLAlchemy 2.x + Psycopg 3 + Alembic foundation.

## Prerequisites

- Python 3.11+
- PostgreSQL 17 (running via the repository's Docker Compose setup; see `docs/database/docker-postgresql.md`)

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
| `DATABASE_URL` | `postgresql+psycopg://serviceflow_app:change_me@localhost:5432/silverline_serviceflow` | PostgreSQL connection string (`postgresql://` is automatically normalized to `postgresql+psycopg://` for Psycopg 3) |
| `DB_ECHO` | `false` | Optional SQLAlchemy SQL logging toggle (must be `false` in `production`) |
| `DB_POOL_SIZE` | `5` | SQLAlchemy connection pool size (`1`–`50`) |
| `DB_MAX_OVERFLOW` | `10` | Maximum overflow connections above `DB_POOL_SIZE` (`0`–`100`) |
| `DB_POOL_TIMEOUT` | `30` | Seconds to wait for a pooled connection before raising a timeout (`1`–`120`) |
| `DB_POOL_RECYCLE` | `1800` | Seconds before recycling idle pooled connections (`60`–`86400`) |
| `DB_CONNECT_TIMEOUT` | `5` | Psycopg 3 TCP connection timeout in seconds (`1`–`60`) |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Allowed browser origins (`http`/`https` `scheme://host[:port]` only; rejects wildcards, credentials, invalid ports, paths, queries, and fragments) |

### Production Configuration Guardrails

When `APP_ENV=production`, startup validation fails fast unless:

- `DEBUG=false`
- `ENABLE_DOCS` is not `true` (OpenAPI `/docs`, `/redoc`, and `/openapi.json` are disabled)
- `DB_ECHO=false`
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

- SQLAlchemy declarative `Base` lives in `app/db/base.py` and configures `MetaData(naming_convention=NAMING_CONVENTION)` aligned with `docs/database/schema-baseline.md` (`pk_`, `fk_`, `uq_`, `ck_`, `idx_`).
- Engine creation (`get_engine`), shutdown disposal (`dispose_engine`, invoked in FastAPI `lifespan`), connectivity probing (`check_database_connectivity`), and request-scoped sessions (`get_db_session` / `DbSessionDep`) live in `app/db/session.py` and `app/api/dependencies.py`.
- Request-scoped sessions roll back uncommitted changes on any unhandled exception and always close in `finally`; service methods own explicit commits.
- Database connection/availability failures (`OperationalError` connection states, `InterfaceError`, `DisconnectionError`, pool `TimeoutError`) are translated by centralized exception handlers into safe HTTP `503` responses (`{"detail": "Database service is temporarily unavailable.", "code": "DATABASE_UNAVAILABLE"}`) without leaking SQL or credentials.
- Alembic is configured in `alembic.ini` and `alembic/env.py` to use `Base.metadata` and `Settings.database_url`.
- **No business tables or migrations** are included in this initialization. Coordinate the initial schema baseline with the team leader.

### Running Against Local Docker PostgreSQL 17

1. Follow `docs/database/docker-postgresql.md` to configure your local untracked root `.env` (`POSTGRES_DB=silverline_serviceflow`, `POSTGRES_USER=serviceflow_app`, `POSTGRES_PASSWORD=<local-password>`) and start PostgreSQL 17 with `docker compose up -d`.
2. Configure your local untracked `backend/.env` so `DATABASE_URL` matches the same credentials and port.
   - **Note for local port conflicts (e.g., native Windows PostgreSQL on `5432`):** Override `POSTGRES_PORT=5433` in your local untracked root `.env` and use `localhost:5433` in your local untracked `backend/.env` without modifying tracked repository defaults.
3. Start FastAPI (`uvicorn app.main:app --reload`) and verify `GET http://localhost:8000/health/ready` returns `{"status":"ready","database":"connected"}`.

## Quality & Testing Commands

```powershell
pytest
ruff check .
ruff format --check .
```

The default `pytest` suite mocks/isolates database access so unit tests run cleanly offline without requiring PostgreSQL. To run the opt-in live PostgreSQL 17 integration tests against your running Docker database:

```powershell
$env:RUN_DB_INTEGRATION_TESTS = "1"
pytest -v -m integration
Remove-Item Env:RUN_DB_INTEGRATION_TESTS
```
