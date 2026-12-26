# Silverline ServiceFlow — Dashboard & Reporting API Contract Proposal (`M3-07`)

> **Status:** **BLOCKED — Proposal for M1 & M2 Sign-Off (`KAN-180`).**  
> Per project rules, **no placeholder endpoints, mock business data, or invented metrics** have been mounted under `/api/v1/` while the required database baseline (`M1-05`), reporting views (`M1-09`), domain modules (`M4`/`M5`/`M6`), and M1/M2 metric sign-offs remain pending.

---

## 1. External Dependencies Blocking `M3-07` (`KAN-180`–`KAN-185`)

| Jira ID | Summary | Current Status | Blocking Dependencies |
|---|---|---|---|
| `KAN-180` | Agree dashboard metrics and filters | **Blocked** (draft proposal ready) | Formal sign-off from **M1** (views) and **M2** (dashboard UI requirements) |
| `KAN-181` | Manager dashboard | **Blocked** | `KAN-180`, `M1-05`, `M1-09` (`vw_open_service_jobs`, `vw_overdue_jobs`, `vw_technician_workload`, `vw_job_payment_summary`), `M4`/`M5`/`M6` tables |
| `KAN-182` | Technician dashboard | **Blocked** | `KAN-180`, `M1-05`, `M1-09` (`vw_part_issue_reconciliation`), `M5` (`technician`, `technician_assignment`, `appointment`), `M6` (technician custody) |
| `KAN-183` | Front Desk dashboard | **Blocked** | `KAN-180`, `M1-05`, `M4` (`service_request`, `service_job`), `M5` (`payment`) |
| `KAN-184` | Pagination and date filters | **Foundation Ready / Endpoint Integration Blocked** | Shared `PaginationDep`, `DateRangeDep`, and `create_sort_dependency` are implemented in `app/api/query_params.py`; endpoint wiring awaits `KAN-181`–`KAN-183` |
| `KAN-185` | Role-based data visibility | **Foundation Ready / Endpoint Integration Blocked** | Shared `VisibilityContext`, `resolve_dashboard_visibility`, `enforce_technician_data_scope`, and role visibility dependencies are implemented in `app/core/reporting.py` and `app/api/dependencies.py`; endpoint wiring awaits `KAN-181`–`KAN-183` |

---

## 2. Already Implemented Reusable Infrastructure

The following M3-07 building blocks are implemented and tested today without inventing business tables or metrics:

1. **Date-range & pagination query parameters (`app/api/query_params.py`):**
   - `PaginationDep` (`page >= 1`, `1 <= page_size <= 100`, `.offset`, `.limit`)
   - `DateRangeDep` (`date_from`, `date_to`, rejects `date_from > date_to` with `400 INVALID_DATE_RANGE`, provides `.to_utc_bounds()` for index-friendly PostgreSQL `TIMESTAMPTZ` filtering)
   - `create_sort_dependency(...)` (strict field allowlist)
   - `PaginatedResponse[T]` (`app/schemas/common.py`)
2. **Role-based visibility enforcement (`app/core/reporting.py`, `app/api/dependencies.py`):**
   - `ManagerDashboardVisibilityDep` (`OWNER_MANAGER` / `dashboard:manager:view`)
   - `TechnicianDashboardVisibilityDep` (`TECHNICIAN` / `dashboard:technician:view`, automatically sets `restricted_to_user_id = current_user.user_id`)
   - `FrontDeskDashboardVisibilityDep` (`FRONT_DESK` / `dashboard:front_desk:view`)
   - `enforce_technician_data_scope(visibility, target_user_id)` (blocks cross-technician record access with `403 CROSS_TECHNICIAN_ACCESS_FORBIDDEN`)
   - `ManagementReportViewerDep` (`OWNER_MANAGER`) and `OperationalReportViewerDep` (`OWNER_MANAGER`, `FRONT_DESK`)

---

## 3. Proposed Endpoints & Source Views (For M1 & M2 Approval — `KAN-180`)

All proposed sources reference **only** entities and views already documented in `docs/development/silverline-serviceflow-database-design.md` (Section 14) and `docs/development/silverline-serviceflow-jira-assignment-guide.md` (`M2-04`, `M3-07`). Exact field names and KPI formulas must be confirmed by M1 and M2 before implementation.

### 3.1 Proposed Manager Dashboard (`GET /api/v1/dashboards/manager`)
- **Authorization:** `ManagerDashboardVisibilityDep` (`OWNER_MANAGER` only)
- **Proposed filters:** `date_from`, `date_to` (`DateRangeDep`)
- **Documented source views / tables to confirm with M1 & M2:**
  - Open & overdue jobs → `vw_open_service_jobs`, `vw_overdue_jobs`
  - Technician workload → `vw_technician_workload`
  - Pending parts approvals → `part_request` (`request_status = 'PENDING'`)
  - Stock & outstanding custody summary → `vw_stock_by_location`, `vw_part_issue_reconciliation`
  - Payment summary → `vw_job_payment_summary`

### 3.2 Proposed Technician Dashboard (`GET /api/v1/dashboards/technician`)
- **Authorization:** `TechnicianDashboardVisibilityDep` (`TECHNICIAN` only; strictly scoped to `visibility.restricted_to_user_id`)
- **Proposed filters:** `date_from`, `date_to` (`DateRangeDep`), `page`, `page_size` (`PaginationDep`)
- **Documented source views / tables to confirm with M1 & M2:**
  - Own active assigned jobs → `technician_assignment` + `service_job` (for authenticated technician only)
  - Own upcoming appointments → `appointment` (for authenticated technician only)
  - Own outstanding parts custody → `vw_part_issue_reconciliation` (for authenticated technician only)

### 3.3 Proposed Front Desk Dashboard (`GET /api/v1/dashboards/front-desk`)
- **Authorization:** `FrontDeskDashboardVisibilityDep` (`FRONT_DESK` only)
- **Proposed filters:** `date_from`, `date_to` (`DateRangeDep`), `page`, `page_size` (`PaginationDep`)
- **Documented source views / tables to confirm with M1 & M2:**
  - Recent/pending service requests → `service_request`
  - Active service jobs lookup summary → `vw_open_service_jobs`
  - Authorized payment tracking → `vw_job_payment_summary` (confirm with M1/M2 whether payment totals are shown to Front Desk)

### 3.4 Proposed Operational Report Endpoints (`/api/v1/reports/*`)
- All list reports will return `PaginatedResponse[T]`, accept `DateRangeDep`, `PaginationDep`, and allowlisted `sort_by`/`sort_order`, and enforce `ManagementReportViewerDep` or `OperationalReportViewerDep`.

---

## 4. Open Decisions Required from M1 & M2 to Unblock `M3-07`

- [ ] **M1:** Confirm `M1-05` schema baseline and `M1-09` SQL view column contracts (`vw_open_service_jobs`, `vw_overdue_jobs`, `vw_technician_workload`, `vw_stock_by_location`, `vw_part_issue_reconciliation`, `vw_job_payment_summary`).
- [ ] **M1:** Confirm whether any summary uses a materialized view and its refresh cadence.
- [ ] **M2:** Confirm exact KPI cards, list widgets, empty-state expectations, and filter fields needed by `frontend/src/app/(dashboard)/dashboard/page.tsx` and `reports/page.tsx`.
- [ ] **M1 / M2 / M5:** Confirm whether `OWNER_MANAGER` may inspect the Front Desk / Technician dashboard views or strictly uses the Manager dashboard.
