# Database Directory

This directory holds PostgreSQL 17 database artifacts owned and coordinated by the team leader:

- `scripts/` — Helper SQL scripts (bootstrap checks, seed references, maintenance).
- `procedures/` — Stored procedures and functions.
- `triggers/` — Database trigger definitions.
- `views/` — Reporting and operational SQL views.

## Ownership Rule

- PostgreSQL 17 runs in a separate team-managed Docker Compose environment.
- Do **not** add a competing PostgreSQL service or modify shared database credentials here.
- Relational schema changes and Alembic baseline migrations are coordinated through the team leader.
