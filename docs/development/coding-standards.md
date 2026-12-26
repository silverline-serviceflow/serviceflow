# Coding, Naming & Review Standards (`M1-02`)

All six team members follow these conventions so frontend, backend, and database work integrate cleanly.

---

## 1. Python / FastAPI (`backend/`)

- **Python version:** 3.11+
- **Formatting & linting:** Ruff (`line-length = 100`, double quotes, rules `E, F, I, B, UP, N`). Always run:
  ```powershell
  ruff check .
  ruff format --check .
  ```
- **Typing:** All public functions, service methods, repository methods, and endpoints must have explicit parameter and return type hints.
- **Naming:**
  - Modules, functions, variables: `snake_case`
  - Classes, Pydantic schemas, SQLAlchemy models: `PascalCase`
  - Constants: `UPPER_SNAKE_CASE`
- **Architecture layers:**
  `Router -> Pydantic Schema -> Service -> Repository -> SQLAlchemy -> PostgreSQL`
  - Routers handle HTTP status codes, validation, and FastAPI dependencies (auth/RBAC/session).
  - Services contain business rules and coordinate transactions.
  - Repositories contain parameterized SQLAlchemy queries and persistence logic.
  - Never expose raw stack traces, SQL errors, or credentials to API clients.
- **Secrets & config:** Load all configuration from environment variables via Pydantic Settings (`app/core/config.py`).

---

## 2. TypeScript / Next.js (`frontend/`)

- **TypeScript:** `strict: true` and `noUncheckedIndexedAccess: true`. Avoid `any`; define explicit interfaces under `src/types/`.
- **Components & files:**
  - File names: `kebab-case.tsx` / `kebab-case.ts`
  - React components and types: `PascalCase`
  - Hooks, helpers, functions: `camelCase` (`use*` prefix for hooks)
  - Constants: `UPPER_SNAKE_CASE`
- **Imports:** Use the `@/*` path alias (e.g., `@/components/ui/button`, `@/services/api-client`).
- **API calls:** Always call FastAPI through `src/services/api-client.ts`. Do not duplicate `fetch()` calls or hardcode backend URLs inside pages.
- **Security:** Never store secrets in `NEXT_PUBLIC_*` environment variables. Never connect directly to PostgreSQL from Next.js.
- **Checks before PR:**
  ```powershell
  npm run lint
  npx tsc --noEmit
  npm run build
  ```

---

## 3. REST API Conventions

- **Versioning:** Prefix business endpoints with `/api/v1/`.
- **Paths:** Use plural lowercase nouns with hyphens (e.g., `/api/v1/service-requests`, `/api/v1/service-jobs`).
- **HTTP methods:** `GET` (read), `POST` (create / explicit action), `PATCH` (partial update), `PUT` (full replace), `DELETE` (remove when allowed).
- **Status codes:** `200` OK, `201` Created, `204` No Content, `400` Bad Request, `401` Unauthorized, `403` Forbidden, `404` Not Found, `409` Conflict, `422` Validation Error, `500` Internal Server Error, `503` Service Unavailable.
- **Error envelope:** Return consistent JSON:
  ```json
  {
    "detail": "Safe human-readable error message.",
    "code": "DESCRIPTIVE_ERROR_CODE"
  }
  ```
- **Pagination (list endpoints):** Standardize on `page` (1-indexed), `page_size` (bounded max, e.g., 100), returning `{ "items": [...], "total": 0, "page": 1, "page_size": 20 }`.
- **Server-side RBAC:** Every protected endpoint enforces authorization in FastAPI for the three exact roles: `MANAGER` (Owner / Manager), `TECHNICIAN`, `FRONT_DESK`.

---

## 4. PostgreSQL 17 Naming & Schema Conventions

- **Identifiers:** `snake_case`, singular table names (e.g., `customer`, `service_request`, `service_job`, `part`, `stock_balance`).
- **Reserved words:** Avoid PostgreSQL reserved words — use `app_user` instead of `user`.
- **Primary keys:** `UUID` named `<entity>_id` (e.g., `customer_id`, `job_id`, `part_id`, `user_id`) generated via `gen_random_uuid()`. Composite primary keys on `technician_skill`, `stock_balance`, and `user_role`.
- **Foreign keys:** Use the referenced table's primary-key name (e.g., `customer_id`, `job_id`, `request_id`, `changed_by_user_id`).
- **Timestamps:** Always `TIMESTAMPTZ` in UTC (`_at` suffix, e.g., `created_at`, `updated_at`).
- **Constraints naming:**
  - Primary key: `pk_<table>`
  - Foreign key: `fk_<table>_<ref>`
  - Unique: `uq_<table>_<column(s)>`
  - Check: `ck_<table>_<rule>`
  - Index: `idx_<table>_<column(s)>`
- **Migrations:** All schema changes go through reviewed Alembic migrations coordinated by `M1`. No undocumented manual schema edits.
- **Transactions:** Stock balance updates and corresponding `stock_movement` ledger rows must always execute inside the same database transaction.

---

## 5. Testing Expectations

- Every new backend feature includes `pytest` tests covering happy path, validation failure, and unauthorized/forbidden access where applicable.
- Transactional inventory operations (`issue`, `consume`, `return`) require boundary and rollback/concurrency tests.
- Use synthetic test data only — never commit real customer details.
- Health/unit tests must pass cleanly without breaking CI.

---

## 6. Pull Request Review Checklist

- Linked Jira reference ID (`[M1-XX]`, `[M2-XX]`, etc.) in branch name, commit(s), and PR title.
- Code matches the conventions above and keeps changes scoped to the ticket.
- Authorization is enforced server-side (not UI-only).
- No `.env` files, secrets, tokens, or real customer data committed.
- Lint, type-check, build, and test evidence attached in the PR description.
- At least one peer review approval before merging.
