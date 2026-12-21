# Development Guidelines

## Branching Convention

- `main` — Stable, reviewed foundation and releases.
- `develop` — Active integration branch (optional if team prefers PRs directly to `main`).
- `feat/<jira-key>-short-description` — Feature work.
- `fix/<jira-key>-short-description` — Bug fixes.
- `docs/<jira-key>-short-description` — Documentation updates.

## Pull Request Checklist

- Frontend: `npm run lint`, `npx tsc --noEmit`, `npm run build`
- Backend: `ruff check .`, `ruff format --check .`, `pytest`
- No `.env` files, secrets, or unapproved schema migrations committed.
