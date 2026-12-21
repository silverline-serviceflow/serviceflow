# Database Documentation

- Engine: **PostgreSQL 17** (managed externally via team Docker Compose).
- Driver: **Psycopg 3** (`postgresql+psycopg://...`).
- ORM: **SQLAlchemy 2.x** with a shared declarative `Base`.
- Migrations: **Alembic** configured in `backend/alembic/`.

## Governance

- Do not create business tables or migrations independently.
- All schema changes are reviewed and baselined with the team leader.
- Keep `backend/app/models/` aligned with the approved relational schema.
