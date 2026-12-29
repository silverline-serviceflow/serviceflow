# Database migrations and role seeds

Revision `0001` creates the [29 approved tables](../../../docs/database/schema-baseline.md)
and inserts `MANAGER`, `TECHNICIAN` and `FRONT_DESK`. It creates no staff accounts.

Revision `0002` adds the sequences behind `customer_code`, `request_number` and
`job_number`. Autogenerate and `alembic check` do not detect sequences.

Revision `0003` makes `part_issue.destination_location_id` nullable for the
confirmed single common `SHOP` stock location workflow (M6-05).

Revision `0004` adds `job_handover` (M4-07).

## Local setup

Start [PostgreSQL 17](../../../docs/database/docker-postgresql.md) with
`docker compose up -d --wait postgres` at the repository root. Match the database,
host port and credentials in `backend/.env`. Use a clean development database.
If an existing database already has tables without a migration history, back it up
and reconcile its schema with M1 before proceeding. Do not stamp it blindly.

Run these commands from `backend/` with the virtual environment activated.

```powershell
python -m alembic upgrade head
python -m alembic current
python -m app.db.seed
python -m alembic check
$env:RUN_DB_INTEGRATION_TESTS = "1"
python -m pytest -v
```

Repeat `python -m app.db.seed` to restore missing roles. Existing IDs and staff
assignments are preserved. The integration suite expects the default database
and user names. Only enable it for a development or test database.

## Changes and rollback

Coordinate schema changes with M1. Update SQLAlchemy metadata, pull the latest
revisions from develop and run `python -m alembic heads`. Generate a child with
`python -m alembic revision --autogenerate -m "describe the change"`. Review both
directions, especially check constraints, data changes and indexes. Resolve
parallel heads before merging. Keep applied revisions immutable.

On a disposable database, use `python -m alembic downgrade -1` to test one
rollback. A full reset with `python -m alembic downgrade base` **drops all
application tables and their data**. Run `python -m alembic upgrade head`
to recreate them. Never reset a shared database as part of a routine update.
