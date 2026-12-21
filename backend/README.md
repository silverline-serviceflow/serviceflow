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

Backend runs at `http://localhost:8000` (OpenAPI docs at `http://localhost:8000/docs`).

## Environment Variables

| Variable | Example | Purpose |
| --- | --- | --- |
| `APP_NAME` | `Silverline ServiceFlow API` | API title shown in metadata & OpenAPI |
| `APP_ENV` | `development` | Environment label (`development`, `staging`, `production`, `test`) |
| `DEBUG` | `true` | Enables debug logging and FastAPI debug flag |
| `DATABASE_URL` | `postgresql+psycopg://silverline_app:change_me@localhost:5432/silverline` | PostgreSQL connection string (Psycopg 3) |
| `CORS_ORIGINS` | `["http://localhost:3000"]` | Allowed browser origins (wildcard `*` rejected) |

Do not commit `.env`.

## Initial Endpoints

- `GET /health/live` — Liveness probe (no database required)
- `GET /health/ready` — Readiness probe (`SELECT 1` against PostgreSQL; HTTP 503 if unavailable)
- `GET /api/v1/` — API identification metadata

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
