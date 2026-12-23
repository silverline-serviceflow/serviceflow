# Database Documentation

- [Docker Compose PostgreSQL 17 Setup (`M1-03`)](./docker-postgresql.md) — Local database startup, health check, connectivity, and volume safety.
- [Shared Relational Schema Baseline (`M1-04`)](./schema-baseline.md) — Approved table contract, constraints, naming rules, open stakeholder decisions, and sign-off checklist.

## Stack

- Engine: **PostgreSQL 17** (`docker-compose.yml` at repository root).
- Driver: **Psycopg 3** (`postgresql+psycopg://...`).
- ORM: **SQLAlchemy 2.x** with a shared declarative `Base`.
- Migrations: **Alembic** configured in `backend/alembic/`.

## Governance

- Do not create business tables or migrations independently.
- All schema changes are reviewed and baselined with the team leader (`M1`).
- Keep `backend/app/models/` aligned with [schema-baseline.md](./schema-baseline.md).
