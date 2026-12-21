# Development Guidelines

- [Collaboration Workflow (`M1-01`)](./collaboration-workflow.md) — Git branching (`main`, `develop`, feature branches), PR review flow, and branch protection checklist.
- [Coding, Naming & Review Standards (`M1-02`)](./coding-standards.md) — Python, TypeScript, REST API, PostgreSQL naming, testing expectations, and PR review checklist.
- [Jira Implementation Flow & Team Assignment Guide](./silverline-serviceflow-implementation-flow-jira-guide.md) — Full 16-stage team playbook and ownership matrix.

## Quick Verification Commands

- **Frontend (`frontend/`):** `npm run lint`, `npx tsc --noEmit`, `npm run build`
- **Backend (`backend/`):** `ruff check .`, `ruff format --check .`, `pytest`
- **Security:** Never commit `.env` files, secrets, tokens, or unapproved schema migrations.
