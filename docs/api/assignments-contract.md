# Job Assignment API Contract (`M5-04` / `KAN-286`)

All endpoints require a valid staff Bearer JWT holding `Permission.JOBS_ASSIGN` (`MANAGER` role via `JobAssignerDep`) and map directly to the approved `technician_assignment` table in `app/models/domain.py` with no schema or Alembic migration changes.

## Integration Contract with M4 (`service_job`)
- **Job status prerequisite:** New assignments and reassignments are allowed only when the job is `APPROVED`, `ASSIGNED`, `IN_PROGRESS`, or `ON_HOLD` (otherwise `422 INVALID_JOB_STATUS`).
- **Atomic status transition (`APPROVED → ASSIGNED`):** When assigning a technician to an `APPROVED` job, the service creates the `ACTIVE` row in `technician_assignment` and calls `ServiceJobService.change_status(..., JobStatus.ASSIGNED, assigned_only=False)` in the **same database transaction** so `service_job.current_status`, `job_status_history`, and `technician_assignment` commit atomically.
- **Active assignment lifetime:** Assignments remain `ACTIVE` while work is underway so assigned technicians keep access to M4 diagnosis and job status endpoints until explicitly marked `COMPLETED` or `CANCELLED` (setting `unassigned_at`).
- **Uniqueness & roles:** Only `ACTIVE` technicians (`employment_status = 'ACTIVE'`) may be assigned. Duplicate `ACTIVE` `(job_id, technician_id)` pairs are rejected with `409 DUPLICATE_ACTIVE_ASSIGNMENT` (also enforced by PostgreSQL partial unique index `uq_active_job_technician`). At most one `ACTIVE` `PRIMARY` technician is permitted per job (`409 PRIMARY_TECHNICIAN_ALREADY_ASSIGNED`); additional technicians may be assigned as `ASSISTANT`.

## Endpoints

| Method | Path | Auth | Status | Description |
|---|---|---|---|---|
| `POST` | `/api/v1/service-jobs/{job_id}/assignments` | `MANAGER` (`jobs:assign`) | `201` | Assign an active technician (transitions `APPROVED → ASSIGNED` atomically). |
| `GET` | `/api/v1/service-jobs/{job_id}/assignments` | `MANAGER` (`jobs:assign`) | `200` | List assignments for a job (optional `assignment_status` filter). |
| `PATCH` | `/api/v1/service-jobs/{job_id}/assignments/{assignment_id}` | `MANAGER` (`jobs:assign`) | `200` | Update role or close an `ACTIVE` assignment (`COMPLETED` / `CANCELLED`). |
| `POST` | `/api/v1/service-jobs/{job_id}/assignments/{assignment_id}/reassign` | `MANAGER` (`jobs:assign`) | `201` | Atomically cancel an `ACTIVE` assignment and assign a different technician. |
| `GET` | `/api/v1/technicians/{technician_id}/assignments` | `MANAGER` (`jobs:assign`) | `200` | List assignments for a technician (optional `assignment_status` filter). |
