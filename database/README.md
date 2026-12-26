# Database Directory

This directory holds PostgreSQL 17 database artifacts owned and coordinated by the team leader:

- `scripts/` — Helper SQL scripts (bootstrap checks, seed references, maintenance).
- `procedures/` — Stored procedures and functions.
- `triggers/` — Database trigger definitions.
- `views/` — Reporting and operational SQL views.

## Ownership Rule

- PostgreSQL 17 runs in the repository Docker Compose service. See [migration and seed instructions](../backend/alembic/versions/README.md).
- Do **not** add a competing PostgreSQL service or modify shared database credentials here.
- Relational schema changes and Alembic baseline migrations are coordinated through the team leader.
