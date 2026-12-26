# Silverline ServiceFlow

Internal staff-only service management and parts accountability system for Silverline Mobile Shop employees. Manages mobile-phone repairs, DTV/4G field services, technicians, service jobs, parts accountability, service payments, and operational reporting.

> **Scope:** Staff-only internal portal with exactly three standard roles (`OWNER_MANAGER`, `TECHNICIAN`, `FRONT_DESK`). Mobile repair and DTV/4G field technicians share the `TECHNICIAN` role and are distinguished by skills and assignments. There is no customer login, no self-registration, no public customer portal, and no retail POS, payroll, or full accounting functionality.

---

## Continuous integration

[ServiceFlow CI](.github/workflows/foundation.yml) runs on pull requests targeting
`develop` or `main`, pushes to either branch, and manual runs in GitHub Actions.

- **Frontend** installs locked dependencies, runs ESLint and TypeScript checks, and builds Next.js.
- **Backend and PostgreSQL 17** runs Ruff, tests a clean migration and rollback, repeats role seeding, recreates the container with its volume intact, and runs pytest against the migrated database.

The workflow generates a temporary database password on the runner. No shared database credentials are required.

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript (strict), Tailwind CSS v4, ESLint, shadcn/ui foundation |
| **Backend** | Python 3.11+, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2.x, Psycopg 3, Alembic, Uvicorn |
| **Database** | PostgreSQL 17 (managed externally in the team's separate Docker Compose environment) |
| **Quality & Tooling** | npm, Python `venv`, pytest, HTTPX, Ruff, Git / GitHub |

---

## Architecture

```text
Browser (Next.js App Router)
    │  src/services/api-client.ts (NEXT_PUBLIC_API_BASE_URL)
    ▼
FastAPI REST API (/api/v1/, /health/live, /health/ready)
    ↓
Pydantic v2 Schemas
    ↓
Service Layer
    ↓
Repository Layer
    ↓
SQLAlchemy 2.x (Psycopg 3)
    ↓
PostgreSQL 17 (team-managed Docker Compose)
```

- The frontend never connects directly to PostgreSQL.
- Business logic stays in the backend service layer, not in Next.js API routes.
- CORS origins are environment-driven (`http://localhost:3000` in local dev) and reject wildcard `*` when credentials are enabled.

---

## Monorepo Folder Structure

```text
adbms/ (silverline-serviceflow)
├── frontend/
│   ├── public/
│   ├── src/
│   │   ├── app/
│   │   │   ├── (auth)/login/
│   │   │   └── (dashboard)/
│   │   │       ├── dashboard/
│   │   │       ├── customers/
│   │   │       ├── service-requests/
│   │   │       ├── service-jobs/
│   │   │       ├── technicians/
│   │   │       ├── appointments/
│   │   │       ├── inventory/
│   │   │       ├── payments/
│   │   │       └── reports/
│   │   ├── components/
│   │   │   ├── ui/
│   │   │   ├── layout/
│   │   │   └── common/
│   │   ├── constants/
│   │   ├── features/
│   │   ├── hooks/
│   │   ├── lib/
│   │   ├── services/
│   │   └── types/
│   ├── .env.local.example
│   ├── components.json
│   ├── eslint.config.mjs
│   ├── next.config.ts
│   ├── package.json
│   ├── postcss.config.mjs
│   ├── tsconfig.json
│   └── README.md
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── dependencies.py
│   │   │   └── v1/
│   │   │       ├── endpoints/health.py
│   │   │       └── router.py
│   │   ├── core/
│   │   ├── db/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   ├── repositories/
│   │   ├── utils/
│   │   └── main.py
│   ├── alembic/
│   │   ├── versions/
│   │   ├── env.py
│   │   └── script.py.mako
│   ├── tests/
│   ├── alembic.ini
│   ├── .env.example
│   ├── pyproject.toml
│   └── README.md
├── database/
│   ├── scripts/
│   ├── procedures/
│   ├── triggers/
│   └── views/
├── docs/
│   ├── architecture/
│   ├── database/
│   ├── api/
│   └── development/
├── .env.example
├── .gitignore
└── README.md
```

---

## Prerequisites

- **Node.js** 20+ (LTS recommended) and **npm**
- **Python** 3.11+
- **Git**
- **PostgreSQL 17** running via the team's separate Docker Compose environment (required only for `/health/ready` and database migrations)

---

## Environment Variable Configuration

Never commit real `.env` or `.env.local` files.

### Frontend (`frontend/.env.local`)

```env
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000/api/v1
```

### Backend (`backend/.env`)

```env
APP_NAME=Silverline ServiceFlow API
APP_ENV=development
DEBUG=true
DATABASE_URL=postgresql+psycopg://silverline_app:change_me@localhost:5432/silverline
CORS_ORIGINS=["http://localhost:3000"]
```

---

## Frontend Installation & Execution

### Windows PowerShell

```powershell
cd frontend
Copy-Item .env.local.example .env.local
npm install
npm run dev
```

### Bash

```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
```

Frontend runs at `http://localhost:3000`.

---

## Backend Installation & Execution

### Windows PowerShell

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

### Bash

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
cp .env.example .env
pip install -e ".[dev]"
uvicorn app.main:app --reload
```

Backend runs at `http://localhost:8000` (Swagger UI at `http://localhost:8000/docs`).

---

## PostgreSQL Connection Configuration

Use [the repository Docker Compose service](docs/database/docker-postgresql.md) and [apply the baseline migration](backend/alembic/versions/README.md). Update `DATABASE_URL` in `backend/.env` with your local credentials:

```env
DATABASE_URL=postgresql+psycopg://<username>:<password>@localhost:5432/<database>
```

> **Database Ownership Rule:** Do not create business tables or Alembic migrations independently. The shared relational schema and initial migration baseline are coordinated by the team leader.

---

## Verifying Frontend–Backend Connectivity

1. Start the backend (`uvicorn app.main:app --reload`).
2. Start the frontend (`npm run dev`).
3. Open `http://localhost:3000/dashboard`.
4. Click **Check Health** inside the **Backend API Connectivity** card.
5. Verify:
   - `GET /health/live` → `Healthy` (HTTP 200)
   - `GET /api/v1/` → `Healthy` (HTTP 200)
   - `GET /health/ready` → `Healthy` when PostgreSQL is reachable (HTTP 200), or `Unavailable` safely (HTTP 503) when offline.

---

## Testing & Lint Commands

### Frontend (`frontend/`)

```powershell
npm run lint
npx tsc --noEmit
npm run build
```

### Backend (`backend/` with `.venv` active)

```powershell
pytest
ruff check .
ruff format --check .
```

---

## Git Branching Conventions

- `main` — Stable, reviewed foundation and releases.
- `feat/<jira-key>-short-description` — New feature work.
- `fix/<jira-key>-short-description` — Bug fixes.
- `docs/<jira-key>-short-description` — Documentation changes.

---

## Adding Future Modules

### Backend
1. Add approved SQLAlchemy ORM models in `app/models/` and import them in `app/models/__init__.py`.
2. Add Pydantic v2 request/response schemas in `app/schemas/<module>.py`.
3. Add database query logic in `app/repositories/<module>.py`.
4. Add business logic and transaction orchestration in `app/services/<module>.py`.
5. Add FastAPI endpoints in `app/api/v1/endpoints/<module>.py` and mount the router in `app/api/v1/router.py`.
6. Add tests in `tests/`.

### Frontend
1. Define API response/request types in `src/types/`.
2. Add API calls in `src/services/` reusing `apiClient` from `src/services/api-client.ts`.
3. Build feature components under `src/features/<module>/`.
4. Wire routes inside `src/app/(dashboard)/<module>/page.tsx`.
5. Reuse UI primitives from `src/components/ui/`.
