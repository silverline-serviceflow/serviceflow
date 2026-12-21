# Silverline ServiceFlow – Frontend

Next.js (App Router) + React + TypeScript (strict) + Tailwind CSS v4 + shadcn/ui foundation.

## Setup

### Windows PowerShell

```powershell
cd frontend
Copy-Item .env.local.example .env.local
npm install
npm run dev
```

### Bash (macOS / Linux / Git Bash)

```bash
cd frontend
cp .env.local.example .env.local
npm install
npm run dev
```

Open `http://localhost:3000`. Visit `http://localhost:3000/dashboard` and click **Check Health** to test connectivity against the FastAPI backend.

## Environment Variables

| Variable | Example | Purpose |
| --- | --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000/api/v1` | Base URL for backend API requests |

Never store secrets in `NEXT_PUBLIC_*` variables.

## Quality Commands

```powershell
npm run lint
npx tsc --noEmit
npm run build
```

## Architecture Conventions

- `src/app/` — App Router layouts and route-group pages (`(auth)`, `(dashboard)`).
- `src/components/ui/` — Reusable shadcn/ui-style primitives (`button`, `card`, `badge`).
- `src/components/layout/` — Shared dashboard chrome (`sidebar`, `topbar`).
- `src/components/common/` — Cross-module helpers (`module-placeholder`, `api-status-checker`).
- `src/services/api-client.ts` — Centralized HTTP client (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`). Never hardcode backend URLs or duplicate `fetch` logic inside pages.
- `src/types/` — Shared API and frontend TypeScript interfaces.
- `src/constants/` — Navigation metadata and role constants.
- `src/lib/` — Runtime config (`config.ts`) and class utility (`utils.ts`).
