# Architecture Overview

Silverline ServiceFlow is a modular monolith composed of:

1. **Frontend (`frontend/`)**: Next.js App Router, React, TypeScript (strict), Tailwind CSS, shadcn/ui foundation.
2. **Backend (`backend/`)**: Python FastAPI following `Router -> Schema -> Service -> Repository -> SQLAlchemy -> PostgreSQL`.
3. **Database**: PostgreSQL 17 running in a separate team-managed Docker Compose environment.

## User Roles (Exactly 3)

- `OWNER_MANAGER` — Owner / Manager oversight, approvals, reporting, and administration.
- `TECHNICIAN` — Mobile repair and DTV/4G field technicians (differentiated by skills and assignments).
- `FRONT_DESK` — Service intake, customer contact recording, appointments, and payment recording.

## Scope Restrictions

- Internal employee-only application (no customer login, self-registration, or public portal).
- No retail POS, payroll, or full accounting modules.
- No premature microservices, Redis, Celery, Kafka, or Kubernetes.
