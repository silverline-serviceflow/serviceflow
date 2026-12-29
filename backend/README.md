# Silverline ServiceFlow – Backend

Python FastAPI + Pydantic v2 + SQLAlchemy 2.x + Psycopg 3 + Alembic backend foundation and M3 core service APIs.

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
| `TOKEN_REVOCATION_BACKEND` | `memory` | PostgreSQL-only durable revocation toggle (`memory` or `database`). `memory` is allowed only in `development`/`test`; `staging` and `production` require `database` |
| `TOKEN_REVOCATION_MAX_ENTRIES` | `10000` | Upper bound for in-memory revocation entries (`100`–`1000000`) |
| `FAILED_LOGIN_BACKEND` | `memory` | Account-level failed-login tracking backend (`memory` or `database`). `memory` is allowed only in `development`/`test`; `staging` and `production` require `database` |
| `FAILED_LOGIN_MAX_ATTEMPTS` | `5` | Consecutive failed login attempts per staff account before temporary lockout (`1`–`100`) |
| `FAILED_LOGIN_WINDOW_SECONDS` | `900` | Failed-login counting window in seconds (`60`–`86400`) |
| `FAILED_LOGIN_LOCKOUT_SECONDS` | `300` | Account lockout cooldown duration in seconds (`30`–`86400`) |
| `AUTH_ARGON2_MAX_CONCURRENCY` | `4` | Max concurrent Argon2id hash/verify operations per process (`1`–`32`) |
| `AUTH_ARGON2_ACQUIRE_TIMEOUT_SECONDS` | `2.0` | Seconds to wait for an Argon2id slot before returning HTTP `503 AUTH_BUSY` |
| `AUTH_LOGIN_RATE_LIMIT_ENABLED` | `true` | Enables built-in process-local sliding-window login rate limiting for local development/single-process setups |
| `AUTH_LOGIN_RATE_LIMIT_MAX_ATTEMPTS` | `10` | Max login attempts per `(client_ip, canonical_account)` pair within the sliding window (`1`–`1000`) |
| `AUTH_LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS` | `20` | Max login attempts per `client_ip` across all accounts within the sliding window (`1`–`2000`) |
| `AUTH_LOGIN_RATE_LIMIT_WINDOW_SECONDS` | `60` | Login rate-limit sliding window in seconds (`10`–`3600`) |
| `TRUSTED_PROXY_IPS` | `[]` | Explicit list of trusted reverse-proxy IPs/CIDRs permitted to supply `X-Forwarded-For` (arbitrary forwarded headers are ignored when unset) |

### Staging & Production Configuration Guardrails

When `APP_ENV` is `staging` or `production`, startup validation fails fast unless:

- `JWT_SECRET_KEY` is a high-entropy, non-placeholder secret meeting the RFC 7518 §3.2 minimum byte length for `JWT_ALGORITHM` (`32` bytes for `HS256`, `48` for `HS384`, `64` for `HS512`)
- `TOKEN_REVOCATION_BACKEND=database` (PostgreSQL; `memory` is rejected; Redis is not used)
- `FAILED_LOGIN_BACKEND=database` (PostgreSQL; `memory` is rejected)
- `DATABASE_URL` includes a non-placeholder password (at least 8 characters, not a weak/placeholder value such as `change_me`, `password`, or `secret`)
- All `CORS_ORIGINS` entries use `https://` and do not target `localhost` / `127.0.0.1` / `::1`

When `APP_ENV=production`, startup validation additionally requires:

- `DEBUG=false`
- `ENABLE_DOCS` is not `true` (OpenAPI `/docs`, `/redoc`, and `/openapi.json` are disabled)
- `DB_ECHO=false`

### Multi-Worker & External Infrastructure Architecture

- **Durable JWT Revocation & Shared Account Lockout (PostgreSQL-only):** `InMemoryTokenRevocationStore` and `InMemoryFailedLoginTracker` are strictly for single-process local development and automated tests. Staging and production enforce `TOKEN_REVOCATION_BACKEND=database` and `FAILED_LOGIN_BACKEND=database`, which fail closed (`HTTP 503 AUTH_SERVICE_UNAVAILABLE`) until the Team Lead approves and migrates the proposed PostgreSQL security tables documented in `docs/database/auth-security-schema-proposal.md`.
- **IP-Based Login Rate Limiting (Reverse Proxy / API Gateway):** The built-in `InMemoryLoginRateLimiter` is process-local and not shared across multiple Uvicorn/Gunicorn workers. Multi-worker staging and production deployments enforce IP-based login rate limiting at the reverse proxy / API gateway and explicitly configure `TRUSTED_PROXY_IPS` so FastAPI only accepts `X-Forwarded-For` from trusted proxy hops.

Do not commit `.env`.

## Implemented Endpoints

- **Operational probes:** `GET /health/live`, `GET /health/ready`, `GET /api/v1/`
- **Staff authentication (`M3-03`):** `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout` (all emit `Cache-Control: no-store` and `Pragma: no-cache`)
- **Staff user & role administration (`M3-05`, `MANAGER` only):** `GET /api/v1/users/roles`, `POST /api/v1/users`, `GET /api/v1/users`, `GET /api/v1/users/{user_id}`, `PATCH /api/v1/users/{user_id}/status`, `PUT /api/v1/users/{user_id}/roles`
- **Customer records (`M4-01`, `MANAGER` and `FRONT_DESK`):** `POST /api/v1/customers`, `GET /api/v1/customers`, `GET /api/v1/customers/{customer_id}`, `PATCH /api/v1/customers/{customer_id}`
- **Customer devices (`M4-02`, `MANAGER` and `FRONT_DESK`):** `POST /api/v1/customers/{customer_id}/devices`, `GET /api/v1/customers/{customer_id}/devices`, `GET /api/v1/devices`, `GET /api/v1/devices/{device_id}`, `PATCH /api/v1/devices/{device_id}`
- **Service requests (`M4-03`, `MANAGER` and `FRONT_DESK`):** `POST /api/v1/service-requests`, `GET /api/v1/service-requests`, `GET /api/v1/service-requests/{request_id}`, `GET /api/v1/service-requests/{request_id}/status`, `GET /api/v1/customers/{customer_id}/service-requests`
- **Request review and job cards (`M4-04`):** `PATCH /api/v1/service-requests/{request_id}/status` and `POST /api/v1/service-requests/{request_id}/jobs` (`MANAGER` only); `GET /api/v1/service-requests/{request_id}/jobs`, `GET /api/v1/service-jobs/{job_id}` (`MANAGER` and `FRONT_DESK`)
- **Job status and history (`M4-06`):** `PATCH /api/v1/service-jobs/{job_id}/status` (`MANAGER`, or the assigned `TECHNICIAN`), `GET /api/v1/service-jobs/{job_id}/status-history` (`MANAGER` and `FRONT_DESK`)
- **Diagnosis (`M4-05`):** `POST /api/v1/service-jobs/{job_id}/diagnosis` (assigned `TECHNICIAN`), `GET /api/v1/service-jobs/{job_id}/diagnosis` (`MANAGER`, or the assigned `TECHNICIAN`)
- **Completion and handover (`M4-07`):** `PUT /api/v1/service-jobs/{job_id}/final-cost` (`MANAGER`), `POST` and `GET /api/v1/service-jobs/{job_id}/handover` (`MANAGER` and `FRONT_DESK`)
- **Search and service history (`M4-08`, `MANAGER` and `FRONT_DESK`):** filters on `GET /api/v1/service-requests`, plus `GET /api/v1/service-jobs`, `GET /api/v1/customers/{customer_id}/service-history`, `GET /api/v1/devices/{device_id}/service-history`
- **Role-specific dashboards (`M3-07`, mock data initially):** `GET /api/v1/dashboards/manager`, `GET /api/v1/dashboards/technician`, `GET /api/v1/dashboards/front-desk`

See `docs/api/README.md` for full contracts and authorization matrices.

## Observability, OpenAPI & Error Contract

- **Request tracing (`X-Request-ID`):** Every HTTP response (including errors and CORS preflight responses) carries an `X-Request-ID` header. Safe incoming `X-Request-ID` headers (`[A-Za-z0-9._-]`, max 128 chars) are propagated; missing or unsafe values are replaced with a generated UUID4. `X-Request-ID` is allowed and exposed via CORS.
- **Structured logging:** Logs include `request_id` correlation and structured HTTP metadata (`method`, `path`, `status_code`, `duration_ms`), using human-readable text in `development`/`test` and single-line JSON in `staging`/`production`. Unhandled HTTP 500 errors emit a single error log containing the traceback and `request_id`.
- **Standard error responses:** Application and HTTP errors preserve response headers (such as `Allow`, `Retry-After`, or `WWW-Authenticate`) and follow the contract:
  ```json
  {
    "detail": "Error message",
    "code": "ERROR_CODE"
  }
  ```
  Validation errors (`HTTP 422`) return `"code": "VALIDATION_ERROR"` with an `"errors"` list sanitized to `{"loc", "msg", "type"}` only (stripping raw user `input`, internal `ctx`, and documentation URLs).

## Database & Alembic Governance

- SQLAlchemy declarative `Base` lives in `app/db/base.py` and configures `MetaData(naming_convention=NAMING_CONVENTION)` aligned with `docs/database/schema-baseline.md` (`pk_`, `fk_`, `uq_`, `ck_`, `idx_`).
- Finalized M3 security & audit ORM models (`app_user`, `role`, `user_role`, `audit_log`) live in `app/models/security.py`, with PostgreSQL SQLAlchemy repositories in `app/repositories/sqlalchemy_security.py`.
- Engine creation (`get_engine`), shutdown disposal (`dispose_engine`, invoked in FastAPI `lifespan`), connectivity probing (`check_database_connectivity`), and request-scoped sessions (`get_db_session` / `DbSessionDep`) live in `app/db/session.py` and `app/api/dependencies.py`.
- Request-scoped sessions roll back uncommitted changes on any unhandled exception and always close in `finally`; repositories/services own explicit commits.
- Database connection/availability failures (`OperationalError` connection states, `InterfaceError`, `DisconnectionError`, pool `TimeoutError`) are translated by centralized exception handlers into safe HTTP `503` responses (`{"detail": "Database service is temporarily unavailable.", "code": "DATABASE_UNAVAILABLE"}`) without leaking SQL or credentials.
- Alembic is configured in `alembic.ini` and `alembic/env.py` to use `Base.metadata` and `Settings.database_url`.
- [Revision 0001](alembic/versions/README.md) creates the 29 approved tables and three staff roles. The 25 domain tables in `app/models/domain.py` share metadata with the security ORM models.

### Running Against Local Docker PostgreSQL 17

1. Follow `docs/database/docker-postgresql.md` to configure your local untracked root `.env` (`POSTGRES_DB=silverline_serviceflow`, `POSTGRES_USER=serviceflow_app`, `POSTGRES_PASSWORD=<local-password>`) and start PostgreSQL 17 with `docker compose up -d`.
2. Configure your local untracked `backend/.env` so `DATABASE_URL` matches the same credentials and port.
   - **Note for local port conflicts (e.g., native Windows PostgreSQL on `5432`):** Override `POSTGRES_PORT=5433` in your local untracked root `.env` and use `localhost:5433` in your local untracked `backend/.env` without modifying tracked repository defaults.
3. From the backend environment run `python -m alembic upgrade head` and `python -m app.db.seed`.
4. Start FastAPI (`uvicorn app.main:app --reload`) and verify `GET http://localhost:8000/health/ready` returns `{"status":"ready","database":"connected"}`.

## Quality & Testing Commands

```powershell
pytest
ruff check .
ruff format --check .
```

The default `pytest` suite isolates database access so unit and repository tests run cleanly offline without requiring PostgreSQL. To run the opt-in live PostgreSQL 17 tests against your running Docker database (the M4 tests use their own temporary schema):

```powershell
$env:RUN_DB_INTEGRATION_TESTS = "1"
pytest -v
Remove-Item Env:RUN_DB_INTEGRATION_TESTS
```
