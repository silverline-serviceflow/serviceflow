# Docker Compose PostgreSQL 17 Setup (`M1-03`)

This guide covers running the shared local **PostgreSQL 17** development database defined in `docker-compose.yml`.

## 1. Configure Environment Variables

Copy `.env.example` to `.env` in the repository root and set a local password (do **not** commit `.env`):

### Windows PowerShell
```powershell
Copy-Item .env.example .env
```

### Bash
```bash
cp .env.example .env
```

Ensure `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_PORT` match your `backend/.env` `DATABASE_URL`:
```env
DATABASE_URL=postgresql+psycopg://serviceflow_app:<your-local-password>@localhost:5432/silverline_serviceflow
```

## 2. Start & Check Health

```powershell
docker compose up -d
docker compose ps
docker compose logs -f postgres
```

Wait until the status shows `healthy` (verified by `pg_isready`).

## 3. Apply the schema and test local connectivity

If port 5432 is occupied, set `POSTGRES_PORT=5433` in the root `.env` and use the same port in `backend/.env` for `DATABASE_URL`. Existing volumes keep their original database credentials. Changing the environment file alone will not rotate them.

Follow the [migration guide](../../backend/alembic/versions/README.md) to create the tables and verify the roles before running integration tests.

Using `psql` inside the container:
```powershell
docker compose exec postgres psql -U serviceflow_app -d silverline_serviceflow -c "SELECT version();"
```

Or via FastAPI once running:
```powershell
curl http://localhost:8000/health/ready
```
Expected response: `{"status":"ready","database":"connected"}`.

## 4. Stop & Volume Persistence

Stop the container while **keeping** the named volume (`silverline_pgdata`):
```powershell
docker compose down
```

> **Caution:** Running `docker compose down -v` **permanently deletes** the `silverline_pgdata` volume and all local database data. Only use `-v` when you intentionally want a clean reset.

## Security Notes

- The configured host port (default `5432`) is bound to `127.0.0.1` only so the database is not exposed on your local network.
- Never commit `.env` or real passwords.
- `docker-compose.yml` fails fast if `POSTGRES_PASSWORD` is unset.
