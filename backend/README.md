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
| `JWT_SECRET_KEY` | `<strong-random-secret>` | HMAC signing secret for staff JWT access tokens (min 32B for `HS256`, 48B for `HS384`, 64B for `HS512`; hidden in `repr` and excluded from `model_dump`/`model_dump_json`; strong non-placeholder required in `staging` and `production`) |
| `JWT_ALGORITHM` | `HS256` | Allowed JWT signing algorithm (`HS256`, `HS384`, or `HS512`) |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Staff access token lifetime in minutes (`5`–`1440`) |
| `JWT_ISSUER` | `silverline-serviceflow-api` | Expected JWT `iss` claim |
| `JWT_AUDIENCE` | `silverline-serviceflow-staff` | Expected JWT `aud` claim |
| `TOKEN_REVOCATION_BACKEND` | `memory` | Token revocation backend (`memory`, `redis`, or `database`). `memory` is allowed only in `development`/`test`; `staging` and `production` require a durable backend (`redis` or `database`) |
| `TOKEN_REVOCATION_REDIS_URL` | `rediss://:secret@redis.internal:6379/0` | Required when `TOKEN_REVOCATION_BACKEND=redis` (excluded from `repr`/`model_dump`) |
| `TOKEN_REVOCATION_MAX_ENTRIES` | `10000` | Upper bound for in-memory revocation entries (`100`–`1000000`) |
| `AUTH_ARGON2_MAX_CONCURRENCY` | `4` | Max concurrent Argon2id hash/verify operations per process (`1`–`32`) |
| `AUTH_ARGON2_ACQUIRE_TIMEOUT_SECONDS` | `2.0` | Seconds to wait for an Argon2id slot before returning HTTP `503 AUTH_BUSY` |
| `AUTH_LOGIN_RATE_LIMIT_ENABLED` | `true` | Enables built-in process-local sliding-window login rate limiting |
| `AUTH_LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | `10` | Max login attempts per `(client_ip, canonical_account)` pair within the sliding window (`1`–`1000`) |
| `AUTH_LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS` | `20` | Max login attempts per `client_ip` across all accounts within the sliding window (`1`–`2000`) |
| `AUTH_LOGIN_RATE_LIMIT_WINDOW_SECONDS` | `60` | Login rate-limit sliding window in seconds (`10`–`3600`) |
| `TRUSTED_PROXY_IPS` | `[]` | Explicit list of trusted reverse-proxy IPs/CIDRs permitted to supply `X-Forwarded-For` (arbitrary forwarded headers are ignored when unset) |

### Staging & Production Configuration Guardrails

When `APP_ENV` is `staging` or `production`, startup validation fails fast unless:

- `JWT_SECRET_KEY` is a high-entropy, non-placeholder secret meeting the RFC 7518 §3.2 minimum byte length for `JWT_ALGORITHM` (`32` bytes for `HS256`, `48` for `HS384`, `64` for `HS512`)
- `TOKEN_REVOCATION_BACKEND` is a durable backend (`redis` or `database`), **not** `memory`
- `DATABASE_URL` includes a non-placeholder password (at least 8 characters, not a weak/placeholder value such as `change_me`, `password`, or `secret`)
- All `CORS_ORIGINS` entries use `https://` and do not target `localhost` / `127.0.0.1` / `::1`

When `APP_ENV=production`, startup validation additionally requires:

- `DEBUG=false`
- `ENABLE_DOCS` is not `true` (OpenAPI `/docs`, `/redoc`, and `/openapi.json` are disabled)
- `DB_ECHO=false`

### External Infrastructure Requirements for Multi-Worker Deployments

- **Durable Token Revocation (`H-1` / `N-1`):** `InMemoryTokenRevocationStore` is strictly for single-process local development and automated tests; it never resets user generation counters and fails closed on capacity exhaustion, but state does not survive restarts or span workers. Staging and production require provisioning either a shared **Redis** instance (with `rediss://` TLS and non-expiring user generation keys) or an approved PostgreSQL revocation/generation column coordinated with `M1`; until provisioned, non-memory backends fail closed with HTTP `503`.
- **Distributed Login Rate Limiting (`H-2` / `N-3`):** The built-in `InMemoryLoginRateLimiter` is **process-local** and does not share counters across multiple Uvicorn/Gunicorn workers or nodes. Multi-worker staging and production deployments must enforce distributed rate limiting at the reverse proxy/ingress (e.g., Nginx, Cloudflare, API gateway) or via a shared Redis backend, and explicitly set `TRUSTED_PROXY_IPS` so forwarded client IPs are resolved safely without trusting arbitrary `X-Forwarded-For` headers.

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
