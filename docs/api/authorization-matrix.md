# Silverline ServiceFlow — Role-Based Authorization Matrix (`M3-04` / `KAN-200`)

> **Status:** Backend baseline implemented in `app/core/rbac.py` and `app/api/dependencies.py` using the Team Lead's authoritative canonical roles (`MANAGER`, `TECHNICIAN`, `FRONT_DESK`). Submitted for formal endpoint-level sign-off by **M1, M2, M4, M5, and M6** alongside open stakeholder decisions (`SD-004`, `SD-013`, `SD-014`).

## 1. Approved Staff Roles

Silverline ServiceFlow is an **internal staff-only application** with **exactly three** security roles. A staff user may hold **multiple roles** simultaneously via `user_role`, and must hold **at least one active role** for application access.

| Canonical Role (`StaffRole` & `role.role_name`) | Display Name | Scope |
|---|---|---|
| `MANAGER` | Owner / Manager | Staff/role administration, job assignment, parts approval/issue, stock adjustments, management reports & Manager dashboard |
| `TECHNICIAN` | Technician | Assigned mobile repair and DTV/4G field work (differentiated by skills/assignments), diagnosis, parts requests, consumption, returns & Technician dashboard |
| `FRONT_DESK` | Front Desk Staff | Internal customer/device contact capture, service request intake, coordination lookups, authorized payment recording & Front Desk dashboard |

### Governance & Cross-Team Alignment Notes
- **No customer accounts:** There is no customer login, public signup, or customer role.
- **No `PARTS_CONTROLLER` role:** Parts approval and issuance are governed by `MANAGER` permissions; parts requests, consumption, and returns are governed by `TECHNICIAN` permissions.
- **Multi-role union semantics:** When a staff member holds multiple roles (e.g., `MANAGER` + `TECHNICIAN`), their effective permissions are the **union** of permissions granted by each assigned role, evaluated live from `app_user` + `user_role` on every request.
- **Cross-team alignment item (`M2`):** Update `frontend/src/constants/navigation.ts` from `OWNER_MANAGER` to `MANAGER` (keeping the UI display label `"Owner / Manager"`).
- **Server-side enforcement:** Hiding navigation items in Next.js (`M2`) is UX guidance only. Every protected FastAPI endpoint must enforce authorization through `app/api/dependencies.py`.

---

## 2. Capability & Permission Matrix

| Capability | Permission Code | `MANAGER` | `TECHNICIAN` | `FRONT_DESK` | Module Owner |
|---|---|---:|---:|---:|---|
| Manage staff accounts | `users:manage` | Yes | No | No | M3 |
| Assign staff roles | `roles:assign` | Yes | No | No | M3 |
| View audit logs | `audit:view` | Yes | No | No | M1 / M3 |
| Manage customer contact records | `customers:manage` | Yes | No | Yes | M4 |
| Manage device records | `devices:manage` | Yes | No | Yes | M4 |
| Create service requests | `service_requests:create` | Yes | No | Yes | M4 |
| View service requests | `service_requests:view` | Yes | No | Yes | M4 |
| Create service jobs | `jobs:create` | Yes | No | No *(confirm `SD-014`)* | M4 |
| View service jobs (role-scoped) | `jobs:view` | Yes (all) | Yes (assigned) | Yes (coordination) | M4 |
| Assign technicians & schedule visits | `jobs:assign` | Yes | No | No | M5 |
| Update any job status | `jobs:status_update_all` | Yes | No | No | M4 |
| Update assigned job status (permitted transitions) | `jobs:status_update_assigned` | No *(uses `jobs:status_update_all`)* | Yes (assigned) | No *(confirm `SD-014`)* | M4 / M5 |
| View own assigned work | `assigned_work:view` | No | Yes | No | M5 |
| Record diagnosis / work performed | `diagnosis:record` | No *(view only)* | Yes (assigned) | No | M4 |
| View diagnosis records | `diagnosis:view` | Yes | Yes (assigned) | No | M4 |
| Record field visit outcomes | `visit_outcome:record` | No | Yes (assigned) | No | M5 |
| Manage parts catalogue | `parts_catalogue:manage` | Yes | No | No | M6 |
| Create parts requests | `parts_request:create` | Yes | Yes (assigned) | No | M6 |
| Approve / reject parts requests | `parts:approve` | Yes *(no self-approval `BR-030`)* | No | No | M6 |
| Issue parts to technician custody | `parts:issue` | Yes | No | No *(confirm `SD-004`)* | M6 |
| Record parts consumption | `parts_consumption:record` | No *(view only)* | Yes (own custody) | No | M6 |
| View parts consumption | `parts_consumption:view` | Yes | Yes (own custody) | No | M6 |
| Record parts returns | `parts_return:record` | No *(view only)* | Yes (own custody) | No *(confirm `SD-014`)* | M6 |
| View parts returns | `parts_return:view` | Yes | Yes (own custody) | No | M6 |
| Record controlled stock adjustments | `stock:adjust` | Yes | No | No | M6 |
| Record service payments | `payments:record` | Yes | No | Yes | M5 |
| View payment summaries | `payments:view` | Yes | No | Yes | M5 |
| Manage warranties | `warranties:manage` | Yes | No | Yes | M5 |
| Manager dashboard | `dashboard:manager:view` | Yes | No | No | M3 / M2 |
| Technician dashboard | `dashboard:technician:view` | No | Yes | No | M3 / M2 |
| Front Desk dashboard | `dashboard:front_desk:view` | No | No | Yes | M3 / M2 |
| Management reports | `reports:management:view` | Yes | No | No | M3 / M1 |
| Operational intake/tracking reports | `reports:operational:view` | Yes | No | Yes | M3 / M1 |

---

## 3. Endpoint-Level Authorization Matrix (For M1, M2, M4, M5 & M6 Review)

### 3.1 Implemented M3 Endpoints

| Method | Path | `MANAGER` | `TECHNICIAN` | `FRONT_DESK` | FastAPI Dependency | Data Scope / Notes | Owner |
|---|---|---:|---:|---:|---|---|---|
| `GET` | `/health/live` | Public | Public | Public | None | Liveness probe | M3 |
| `GET` | `/health/ready` | Public | Public | Public | None | PostgreSQL readiness probe | M3 |
| `GET` | `/api/v1/` | Public | Public | Public | None | API metadata | M3 |
| `POST` | `/api/v1/auth/login` | Public (staff) | Public (staff) | Public (staff) | None | Active staff with >=1 role only; `no-store` | M3 |
| `GET` | `/api/v1/auth/me` | Allow | Allow | Allow | `CurrentUserDep` | Authenticated user's own profile | M3 |
| `POST` | `/api/v1/auth/logout` | Allow | Allow | Allow | `CurrentUserDep` | Revokes caller's active JWT `jti` | M3 |
| `GET` | `/api/v1/users/roles` | Allow | Deny (403) | Deny (403) | `UserAdminDep` | Lists the 3 approved roles | M3 |
| `POST` | `/api/v1/users` | Allow | Deny (403) | Deny (403) | `UserAdminDep` | Creates staff user; audited | M3 |
| `GET` | `/api/v1/users` | Allow | Deny (403) | Deny (403) | `UserAdminDep` | Paginated staff directory | M3 |
| `GET` | `/api/v1/users/{user_id}` | Allow | Deny (403) | Deny (403) | `UserAdminDep` | Staff account detail | M3 |
| `PATCH` | `/api/v1/users/{user_id}/status` | Allow | Deny (403) | Deny (403) | `UserAdminDep` | Blocks self-deactivation; revokes tokens | M3 |
| `PUT` | `/api/v1/users/{user_id}/roles` | Allow | Deny (403) | Deny (403) | `UserAdminDep` | Blocks self-demotion; multi-role supported | M3 |
| `GET` | `/api/v1/dashboards/manager` | Allow | Deny (403) | Deny (403) | `ManagerDashboardVisibilityDep` | Organization-wide summary (mock initially) | M3 |
| `GET` | `/api/v1/dashboards/technician` | Deny (403)* | Allow | Deny (403) | `TechnicianDashboardVisibilityDep` | Strictly scoped to caller's `user_id` (*allowed if also holds `TECHNICIAN`) | M3 |
| `GET` | `/api/v1/dashboards/front-desk` | Deny (403)* | Deny (403) | Allow | `FrontDeskDashboardVisibilityDep` | Front desk intake summary (*allowed if also holds `FRONT_DESK`) | M3 |

### 3.2 Planned M4, M5 & M6 Endpoints (Proposed Alignment Matrix)

| Method | Planned Resource Path | `MANAGER` | `TECHNICIAN` | `FRONT_DESK` | Recommended Dependency | Data Scope / Governance Rule | Owner |
|---|---|---:|---:|---:|---|---|---|
| `GET/POST/PATCH` | `/api/v1/customers*` | Allow | Deny (403) | Allow | `require_permissions(Permission.CUSTOMERS_MANAGE)` | Internal customer contact records | M4 |
| `GET/POST/PATCH` | `/api/v1/devices*` | Allow | Deny (403) | Allow | `require_permissions(Permission.DEVICES_MANAGE)` | Customer device registry | M4 |
| `POST` | `/api/v1/service-requests` | Allow | Deny (403) | Allow | `ServiceIntakeDep` | Walk-in / phone intake | M4 |
| `GET` | `/api/v1/service-requests*` | Allow | Deny (403) | Allow | `require_permissions(Permission.SERVICE_REQUESTS_VIEW)` | Intake queue & status lookup | M4 |
| `POST` | `/api/v1/service-jobs` | Allow | Deny (403) | Confirm `SD-014` | `require_permissions(Permission.JOBS_CREATE)` | Job creation from request | M4 |
| `GET` | `/api/v1/service-jobs*` | All | Assigned only | Coordination | `require_permissions(Permission.JOBS_VIEW)` | Technician filtered by `assigned_technician_id` | M4 |
| `PATCH` | `/api/v1/service-jobs/{id}/status` | Any valid | Assigned only | Confirm `SD-014` | `JOBS_STATUS_UPDATE_ALL` / `JOBS_STATUS_UPDATE_ASSIGNED` | Enforce state machine + ownership | M4 |
| `POST/PATCH` | `/api/v1/service-jobs/{id}/diagnosis` | View only | Assigned only | Deny (403) | `DiagnosisRecorderDep` | Assigned technician only | M4 |
| `POST/PATCH` | `/api/v1/service-jobs/{id}/assignments` | Allow | Deny (403) | Deny (403) | `JobAssignerDep` | Technician assignment & reassignment | M5 |
| `GET/POST/PATCH` | `/api/v1/appointments*` | Allow | Own visits | View/schedule* | `JobAssignerDep` / `VisitOutcomeRecorderDep` | Confirm Front Desk appointment confirmation rights | M5 |
| `POST` | `/api/v1/appointments/{id}/outcome` | Deny (403)* | Assigned only | Deny (403) | `VisitOutcomeRecorderDep` | Field visit outcome logging | M5 |
| `POST/GET` | `/api/v1/payments*` | Allow | Deny (403) | Allow | `PaymentRecorderDep` | Authorized payment recording & summaries | M5 |
| `POST/GET/PATCH` | `/api/v1/warranties*` | Allow | Deny (403) | Allow | `require_permissions(Permission.WARRANTIES_MANAGE)` | Service/part warranty registration & lookup | M5 |
| `GET/POST/PATCH` | `/api/v1/parts*` | Manage | View/search | View/search* | `require_permissions(Permission.PARTS_CATALOGUE_MANAGE)` | Catalogue mutations Manager-only | M6 |
| `POST` | `/api/v1/part-requests` | Allow | Assigned job | Deny (403) | `PartsRequesterDep` | Request parts for active job | M6 |
| `POST` | `/api/v1/part-requests/{id}/approve` | Allow | Deny (403) | Deny (403) | `PartsApproverDep` | Enforce `BR-030` (no self-approval) | M6 |
| `POST` | `/api/v1/part-issues` | Allow | Deny (403) | Confirm `SD-004` | `require_permissions(Permission.PARTS_ISSUE)` | Issue stock to technician custody | M6 |
| `POST` | `/api/v1/part-consumptions` | View only | Own custody | Deny (403) | `PartsConsumptionRecorderDep` | Enforce custody balance <= issued | M6 |
| `POST` | `/api/v1/part-returns` | View only | Own custody | Confirm `SD-014` | `PartsReturnRecorderDep` | Return unused/defective parts | M6 |
| `POST` | `/api/v1/stock-adjustments` | Allow | Deny (403) | Deny (403) | `require_permissions(Permission.STOCK_ADJUST)` | Controlled stock adjustment + audit | M6 |
| `GET` | `/api/v1/reports/*` | Allow | Deny (403) | Operational only | `ManagementReportViewerDep` / `OperationalReportViewerDep` | Backed by `M1-09` views once approved | M3 / M1 |

---

## 4. Reusable FastAPI Dependencies for M4, M5, and M6

Import from `app.api.dependencies`:

```python
from app.api.dependencies import (
    CurrentUserDep,
    DiagnosisRecorderDep,
    FrontDeskUserDep,
    JobAssignerDep,
    ManagerUserDep,
    PartsApproverDep,
    PaymentRecorderDep,
    ServiceIntakeDep,
    TechnicianUserDep,
    require_permissions,
    require_roles,
)
from app.core.rbac import Permission, StaffRole
```

- **Role check:** `current_user: ManagerUserDep` or `Depends(require_roles(StaffRole.MANAGER, StaffRole.FRONT_DESK))`
- **Permission check:** `current_user: PartsApproverDep` or `Depends(require_permissions(Permission.PARTS_ISSUE))`
- **HTTP semantics:**
  - Missing, invalid, expired, revoked, or inactive credentials -> `401 Unauthorized` (`WWW-Authenticate: Bearer`)
  - Valid active staff account without required role/permission -> `403 Forbidden` (`INSUFFICIENT_ROLE` or `INSUFFICIENT_PERMISSIONS`)

---

## 5. Cross-Team Sign-Off Checklist (`KAN-200`)

- [ ] **M1** — Confirm alignment between `role.role_name` (`MANAGER`, `TECHNICIAN`, `FRONT_DESK`) in `M1-05` and this endpoint matrix
- [ ] **M2** — Confirm role-aware navigation (`MANAGER` code with `"Owner / Manager"` display label) and Bearer token handling (`M2-03`)
- [ ] **M4** — Confirm service intake, job creation, diagnosis, and `SD-014` transitions
- [ ] **M5** — Confirm technician assignment, appointment scheduling, and payment/warranty permissions
- [ ] **M6** — Confirm parts request/approval/issue/consumption/return and `SD-004` issuer rules
