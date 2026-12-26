# Silverline ServiceFlow — Dashboard & Reporting API Contract (`M3-07`)

> **Status:** **Mock-Backed Role Dashboards Implemented (`KAN-181`–`KAN-185`)** per Team Lead architectural directive.
> All three role-specific dashboard endpoints (`/api/v1/dashboards/manager`, `/technician`, `/front-desk`) are mounted and return structured, explicitly tagged synthetic data (`"data_source": "mock"`) behind a swappable `DashboardDataProvider` protocol. Live database query integration and `/api/v1/reports/*` endpoints await `M1-05` (baseline migration), `M1-09` (reporting views), and `M4`/`M5`/`M6` operational tables.

---

## 1. Status & Dependency Breakdown (`KAN-180`–`KAN-185`)

| Jira ID | Summary | Current Status | Notes / Remaining External Dependencies |
|---|---|---|---|
| `KAN-180` | Agree dashboard metrics and filters | **Contract Published — Pending M1/M2 Sign-Off** | Initial metric schemas implemented for mock integration; formal M1/M2 confirmation required before locking live SQL view mappings |
| `KAN-181` | Manager dashboard | **Implemented (Mock-Backed)** | `GET /api/v1/dashboards/manager`; swap `MockDashboardDataProvider` for `M1-09` views (`vw_open_service_jobs`, `vw_overdue_jobs`, `vw_technician_workload`, `vw_stock_by_location`, `vw_part_issue_reconciliation`, `vw_job_payment_summary`) once `M4`/`M5`/`M6` land |
| `KAN-182` | Technician dashboard | **Implemented (Mock-Backed)** | `GET /api/v1/dashboards/technician`; scoped to authenticated `technician_user_id`; live queries await `M5` & `M6` tables + `vw_part_issue_reconciliation` |
| `KAN-183` | Front Desk dashboard | **Implemented (Mock-Backed)** | `GET /api/v1/dashboards/front-desk`; live queries await `M4` (`service_request`, `service_job`) & `M5` (`payment`) |
| `KAN-184` | Pagination and date filters | **Implemented** | `DateRangeDep` (`date_from`, `date_to`, `400 INVALID_DATE_RANGE`) and `PaginationDep` (`page`, `page_size`) wired into dashboard endpoints and tested |
| `KAN-185` | Role-based data visibility | **Implemented** | `ManagerDashboardVisibilityDep`, `TechnicianDashboardVisibilityDep`, `FrontDeskDashboardVisibilityDep`, and `enforce_technician_data_scope` enforced on every dashboard route (supports multi-role staff accounts) |

---

## 2. Implemented Role-Specific Dashboard Endpoints

All dashboard responses carry `X-API-Version: v1`, `X-Request-ID`, and `"data_source": "mock"` until replaced by live PostgreSQL views.

### 2.1 Manager Dashboard — `GET /api/v1/dashboards/manager`

- **Authorization:** `MANAGER` role (`ManagerDashboardVisibilityDep`); other single roles receive `403 DASHBOARD_SCOPE_FORBIDDEN`.
- **Query parameters:** `date_from` (`YYYY-MM-DD`, optional), `date_to` (`YYYY-MM-DD`, optional).
- **Planned live sources (`M1-09`):** `vw_open_service_jobs`, `vw_overdue_jobs`, `vw_technician_workload`, `part_request`, `vw_stock_by_location`, `vw_part_issue_reconciliation`, `vw_job_payment_summary`.

**Example Response (`200 OK`):**
```json
{
  "data_source": "mock",
  "generated_at": "2026-12-26T20:00:00Z",
  "date_range": {
    "date_from": "2026-12-01",
    "date_to": "2026-12-31"
  },
  "job_summary": {
    "open_jobs": 14,
    "overdue_jobs": 2,
    "in_progress_jobs": 8,
    "completed_jobs_in_range": 19
  },
  "pending_approvals": {
    "pending_part_requests": 3
  },
  "technician_workload": [
    {"technician_name": "Synthetic Tech A (Mobile)", "active_job_count": 4},
    {"technician_name": "Synthetic Tech B (DTV/4G)", "active_job_count": 3},
    {"technician_name": "Synthetic Tech C (Field)", "active_job_count": 1}
  ],
  "inventory_alerts": {
    "low_stock_parts_count": 2,
    "technicians_with_outstanding_custody": 3
  },
  "payment_summary": {
    "total_collected_amount": "148500.00",
    "outstanding_balance_amount": "26750.00"
  }
}
```

---

### 2.2 Technician Dashboard — `GET /api/v1/dashboards/technician`

- **Authorization:** `TECHNICIAN` role (`TechnicianDashboardVisibilityDep`); strictly scoped to `visibility.restricted_to_user_id == current_user.user_id`.
- **Query parameters:** `date_from`, `date_to`, `page` (`>= 1`, default `1`), `page_size` (`1`–`100`, default `20`).
- **Planned live sources (`M1-09` / `M5` / `M6`):** `technician_assignment`, `service_job`, `appointment`, `vw_part_issue_reconciliation`.

**Example Response (`200 OK`):**
```json
{
  "data_source": "mock",
  "generated_at": "2026-12-26T20:00:00Z",
  "date_range": {"date_from": null, "date_to": null},
  "technician_user_id": "2c2b6d90-2a4a-4cf0-91fd-66974f524c10",
  "assigned_jobs_count": 3,
  "upcoming_appointments_count": 2,
  "outstanding_custody_items_count": 2,
  "assigned_jobs": {
    "items": [
      {
        "job_number": "JOB-2026-0101",
        "job_type": "MOBILE_REPAIR",
        "service_mode": "IN_STORE",
        "priority": "HIGH",
        "current_status": "IN_PROGRESS",
        "target_completion_at": "2026-12-27T02:00:00Z"
      }
    ],
    "total": 3,
    "page": 1,
    "page_size": 20,
    "total_pages": 1
  },
  "upcoming_appointments": [
    {
      "job_number": "JOB-2026-0104",
      "scheduled_start": "2026-12-27T00:00:00Z",
      "scheduled_end": "2026-12-27T02:00:00Z",
      "visit_status": "CONFIRMED",
      "customer_confirmation_status": "CONFIRMED"
    }
  ],
  "outstanding_parts_custody": [
    {
      "sku": "SKU-LCD-SAM-A54",
      "part_name": "Samsung A54 Display Assembly",
      "job_number": "JOB-2026-0101",
      "issued_quantity": "1.000",
      "consumed_quantity": "0.000",
      "returned_quantity": "0.000",
      "outstanding_quantity": "1.000"
    }
  ]
}
```

---

### 2.3 Front Desk Dashboard — `GET /api/v1/dashboards/front-desk`

- **Authorization:** `FRONT_DESK` role (`FrontDeskDashboardVisibilityDep`).
- **Query parameters:** `date_from`, `date_to`, `page` (`>= 1`, default `1`), `page_size` (`1`–`100`, default `20`).
- **Planned live sources (`M4` / `M5` / `M1-09`):** `service_request`, `vw_open_service_jobs`, `vw_job_payment_summary`.

**Example Response (`200 OK`):**
```json
{
  "data_source": "mock",
  "generated_at": "2026-12-26T20:00:00Z",
  "date_range": {"date_from": null, "date_to": null},
  "intake_summary": {
    "new_requests_count": 6,
    "under_review_requests_count": 4,
    "active_jobs_count": 14,
    "pending_payments_count": 5
  },
  "recent_service_requests": {
    "items": [
      {
        "request_number": "REQ-2026-0412",
        "customer_name": "Synthetic Customer 1",
        "service_category": "MOBILE_REPAIR",
        "request_channel": "WALK_IN",
        "request_status": "NEW",
        "requested_at": "2026-12-26T18:00:00Z"
      }
    ],
    "total": 3,
    "page": 1,
    "page_size": 20,
    "total_pages": 1
  }
}
```

---

## 3. Swapping Mock Data for Live PostgreSQL Views (`M1-09`)

`DashboardService` depends only on the `DashboardDataProvider` protocol (`backend/app/services/dashboards.py`). Once `M1-05`, `M1-09`, and `M4`/`M5`/`M6` operational tables are available:

1. Implement `SqlAlchemyDashboardDataProvider(db: Session)` querying the approved `M1-09` views with `date_range.to_utc_bounds()` and `pagination.offset` / `pagination.limit`.
2. Switch `get_dashboard_service()` in `backend/app/api/dependencies.py` from `MockDashboardDataProvider` to `SqlAlchemyDashboardDataProvider` and update `data_source` to `"database"`.
3. Mount `/api/v1/reports/*` list reports using `ManagementReportViewerDep` and `OperationalReportViewerDep`.

---

## 4. Open Decisions Required from M1 & M2

- [ ] **M1:** Confirm `M1-09` SQL view column contracts (`vw_open_service_jobs`, `vw_overdue_jobs`, `vw_technician_workload`, `vw_stock_by_location`, `vw_part_issue_reconciliation`, `vw_job_payment_summary`).
- [ ] **M2:** Confirm that the mock JSON contracts in Section 2 satisfy `frontend/src/app/(dashboard)/dashboard/page.tsx` widget requirements.
- [ ] **M1 / M2 / M5:** Confirm whether `FRONT_DESK` should view only `pending_payments_count` (current mock) or also aggregate payment amounts.
