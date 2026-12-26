# Silverline ServiceFlow — Role-Based Authorization Matrix (`M3-04` / `KAN-200`)

> **Status:** Backend baseline implemented in `app/core/rbac.py` and `app/api/dependencies.py`. Pending formal sign-off from **M1, M2, M4, M5, and M6** alongside open stakeholder decisions (`SD-004`, `SD-013`, `SD-014`).

## 1. Approved Staff Roles

Silverline ServiceFlow is an **internal staff-only application** with **exactly three** security roles:

| Canonical Role (`StaffRole`) | Display Name | Scope |
|---|---|---|
| `OWNER_MANAGER` | Owner / Manager | Staff/role administration, job assignment, parts approval/issue, stock adjustments, management reports |
| `TECHNICIAN` | Technician | Assigned mobile repair and DTV/4G field work (differentiated by skills/assignments), diagnosis, parts requests, consumption, returns |
| `FRONT_DESK` | Front Desk Staff | Internal customer/device contact capture, service request intake, coordination lookups, authorized payment recording |

### Governance & Cross-Team Alignment Notes
- **No customer accounts:** There is no customer login, public signup, or customer role.
- **No `PARTS_CONTROLLER` role:** Parts approval and issuance are governed by `OWNER_MANAGER` permissions; parts requests, consumption, and returns are governed by `TECHNICIAN` permissions.
- **Cross-team alignment item (`M1`):** `docs/database/schema-baseline.md` currently lists `MANAGER` in `role.role_name`, whereas project rules, root `README.md`, M2 (`frontend/src/constants/navigation.ts`), and M3 (`StaffRole`) use `OWNER_MANAGER`. Align `role.role_name` to `OWNER_MANAGER` before finalizing `M1-05`.
- **Server-side enforcement:** Hiding navigation items in Next.js (`M2`) is UX guidance only. Every protected FastAPI endpoint must enforce authorization through `app/api/dependencies.py`.

---

## 2. Permission Matrix

| Capability | Permission Code | `OWNER_MANAGER` | `TECHNICIAN` | `FRONT_DESK` | Module Owner |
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

## 3. Reusable FastAPI Dependencies for M4, M5, and M6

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

- **Role check:** `current_user: ManagerUserDep` or `Depends(require_roles(StaffRole.OWNER_MANAGER, StaffRole.FRONT_DESK))`
- **Permission check:** `current_user: PartsApproverDep` or `Depends(require_permissions(Permission.PARTS_ISSUE))`
- **HTTP semantics:**
  - Missing, invalid, expired, revoked, or inactive credentials → `401 Unauthorized` (`WWW-Authenticate: Bearer`)
  - Valid active staff account without required role/permission → `403 Forbidden` (`INSUFFICIENT_ROLE` or `INSUFFICIENT_PERMISSIONS`)

---

## 4. Sign-Off Checklist (`KAN-200`)

- [ ] **M1** — Align `role.role_name` (`OWNER_MANAGER`) in `schema-baseline.md` and `M1-05`
- [ ] **M2** — Confirm role-aware navigation & Bearer token handling (`M2-03`)
- [ ] **M4** — Confirm service intake, job creation, diagnosis, and `SD-014` transitions
- [ ] **M5** — Confirm technician assignment, appointment scheduling, and payment/warranty permissions
- [ ] **M6** — Confirm parts request/approval/issue/consumption/return and `SD-004` issuer rules
