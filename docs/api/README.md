# API Documentation

- Base URL (local): `http://localhost:8000`
- Versioned prefix: `/api/v1` (emits `X-API-Version: v1`)
- Interactive OpenAPI docs (development/test): `http://localhost:8000/docs`

## Documentation Index

- [conventions.md](conventions.md) — Shared success responses, error envelopes, pagination, sorting, filtering, versioning, and deprecation standards (`M3-06`).
- [auth-contract.md](auth-contract.md) — Staff authentication (`Bearer` JWT) and user administration API contract (`M3-03`, `M3-05`).
- [authorization-matrix.md](authorization-matrix.md) — Three-role RBAC permission & endpoint-level authorization matrix for M1/M2/M4/M5/M6 review (`M3-04`).
- [dashboard-reporting-contract.md](dashboard-reporting-contract.md) — Role-specific mock dashboard API contracts and `M1-09` live view swap-in plan (`M3-07`).
- [auth-security-schema-proposal.md](../database/auth-security-schema-proposal.md) — Proposed PostgreSQL 17 tables/columns for durable JWT revocation and shared account failed-login tracking (awaiting Team Lead approval).

## Implemented Endpoints

### Operational Probes (Unversioned)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health/live` | Public | Liveness probe (does not require database) |
| `GET` | `/health/ready` | Public | Readiness probe (verifies PostgreSQL connectivity) |
| `GET` | `/api/v1/` | Public | API identification metadata |

### Staff Authentication (`M3-03`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/auth/login` | Public (staff-only) | Authenticate active staff account and issue signed Bearer JWT (`Cache-Control: no-store`) |
| `GET` | `/api/v1/auth/me` | Bearer JWT | Retrieve current active staff user profile and assigned roles |
| `POST` | `/api/v1/auth/logout` | Bearer JWT | Revoke current access token (`jti`) |

### Staff User & Role Administration (`M3-05`, `MANAGER` only)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/users/roles` | `MANAGER` | List the three approved roles (`MANAGER`, `TECHNICIAN`, `FRONT_DESK`) |
| `POST` | `/api/v1/users` | `MANAGER` | Create internal staff account with one or more approved roles |
| `GET` | `/api/v1/users` | `MANAGER` | Paginated, sorted, filtered staff user list |
| `GET` | `/api/v1/users/{user_id}` | `MANAGER` | Retrieve staff user details |
| `PATCH` | `/api/v1/users/{user_id}/status` | `MANAGER` | Activate or deactivate staff account |
| `PUT` | `/api/v1/users/{user_id}/roles` | `MANAGER` | Assign approved roles (`MANAGER`, `TECHNICIAN`, `FRONT_DESK`) |

### Customer Records (`M4-01`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/customers` | `MANAGER`, `FRONT_DESK` | Record a customer; `409 POSSIBLE_DUPLICATE_CUSTOMER` unless `allow_duplicate_phone` is `true` |
| `GET` | `/api/v1/customers` | `MANAGER`, `FRONT_DESK` | Paginated customers; filter by `search` or complete `phone` |
| `GET` | `/api/v1/customers/{customer_id}` | `MANAGER`, `FRONT_DESK` | Retrieve one customer |
| `PATCH` | `/api/v1/customers/{customer_id}` | `MANAGER`, `FRONT_DESK` | Update the supplied contact details |

### Customer Devices (`M4-02`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/customers/{customer_id}/devices` | `MANAGER`, `FRONT_DESK` | Record a device; `409 DEVICE_ALREADY_RECORDED` if the serial/IMEI exists |
| `GET` | `/api/v1/customers/{customer_id}/devices` | `MANAGER`, `FRONT_DESK` | Paginated devices of one customer |
| `GET` | `/api/v1/devices` | `MANAGER`, `FRONT_DESK` | Paginated devices; filter by `search` or complete `serial_imei` |
| `GET` | `/api/v1/devices/{device_id}` | `MANAGER`, `FRONT_DESK` | Retrieve one device |
| `PATCH` | `/api/v1/devices/{device_id}` | `MANAGER`, `FRONT_DESK` | Update the supplied details; the owner cannot change |

### Service Requests (`M4-03`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/service-requests` | `MANAGER`, `FRONT_DESK` | Record a request; `422 DEVICE_CUSTOMER_MISMATCH` if the device belongs to someone else |
| `GET` | `/api/v1/service-requests` | `MANAGER`, `FRONT_DESK` | Paginated requests; filter by `search`, `request_status`, `service_category`, `date_from`, `date_to` or complete `request_number` |
| `GET` | `/api/v1/service-requests/{request_id}` | `MANAGER`, `FRONT_DESK` | Retrieve one request |
| `GET` | `/api/v1/service-requests/{request_id}/status` | `MANAGER`, `FRONT_DESK` | Retrieve only the current status |
| `GET` | `/api/v1/customers/{customer_id}/service-requests` | `MANAGER`, `FRONT_DESK` | Paginated requests of one customer |

### Request Review & Job Cards (`M4-04`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `PATCH` | `/api/v1/service-requests/{request_id}/status` | `MANAGER` | Mark a request under review, rejected or cancelled; `422 INVALID_REQUEST_STATUS` if not allowed |
| `POST` | `/api/v1/service-requests/{request_id}/jobs` | `MANAGER` | Create a job card and mark the request converted |
| `GET` | `/api/v1/service-requests/{request_id}/jobs` | `MANAGER`, `FRONT_DESK` | Paginated jobs of one request |
| `GET` | `/api/v1/service-jobs/{job_id}` | `MANAGER`, `FRONT_DESK` | Retrieve one job card |

### Job Status & History (`M4-06`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `PATCH` | `/api/v1/service-jobs/{job_id}/status` | `MANAGER`, assigned `TECHNICIAN` | Change the status with an optional `change_note`; `422 INVALID_JOB_STATUS` if the change is not allowed |
| `GET` | `/api/v1/service-jobs/{job_id}/status-history` | `MANAGER`, `FRONT_DESK` | Paginated status changes, newest first |

Allowed transitions, agreed by the team:

| From | To |
| --- | --- |
| `CREATED` | `AWAITING_CUSTOMER_APPROVAL`, `APPROVED`, `CANCELLED` |
| `AWAITING_CUSTOMER_APPROVAL` | `APPROVED`, `CANCELLED` |
| `APPROVED` | `ASSIGNED`, `CANCELLED` |
| `ASSIGNED` | `IN_PROGRESS`, `CANCELLED` |
| `IN_PROGRESS` | `ON_HOLD`, `COMPLETED` |
| `ON_HOLD` | `IN_PROGRESS`, `CANCELLED` |
| `COMPLETED` | `CLOSED` |

Technicians with an active assignment can change a job to `IN_PROGRESS`, `ON_HOLD` or `COMPLETED`. The backend service writes `job_status_history`, so a database trigger must not write it too.

### Diagnosis & Work Performed (`M4-05`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/service-jobs/{job_id}/diagnosis` | Assigned `TECHNICIAN` | Record findings, with optional `recommended_action`, `work_performed` and `notes`; `403 JOB_NOT_ASSIGNED`, `422 JOB_FINISHED` for cancelled or closed jobs |
| `GET` | `/api/v1/service-jobs/{job_id}/diagnosis` | `MANAGER`, assigned `TECHNICIAN` | Paginated records, newest first |

A job can have several records. Records cannot be edited; add a new one to correct or update findings. The server sets the technician and time.

### Completion & Handover (`M4-07`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `PUT` | `/api/v1/service-jobs/{job_id}/final-cost` | `MANAGER` | Set or correct the final cost; use `0` for free work |
| `POST` | `/api/v1/service-jobs/{job_id}/handover` | `MANAGER`, `FRONT_DESK` | Record `received_by_name`, `outcome` (`RESOLVED` or `NOT_RESOLVED`) and an optional `note`, once per job |
| `GET` | `/api/v1/service-jobs/{job_id}/handover` | `MANAGER`, `FRONT_DESK` | Get a job's handover |

Both can only be recorded while a job is `COMPLETED` (`422 JOB_NOT_COMPLETED`).

Proposed rules for `PATCH /api/v1/service-jobs/{job_id}/status`, awaiting team confirmation:

- **`COMPLETED`** needs a diagnosis with `work_performed` (`422 WORK_NOT_RECORDED`).
- **`CLOSED`** needs a final cost, `COMPLETED` payments that cover it, and a handover (`422 JOB_NOT_READY_TO_CLOSE`, with the reasons in `detail`). Every issued part must then be used, returned or written off (`409 JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS`).

### Search & Service History (`M4-08`)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/service-jobs` | `MANAGER`, `FRONT_DESK` | Paginated jobs; filter by `search`, `current_status`, `job_type`, `technician_id`, `date_from`, `date_to` |
| `GET` | `/api/v1/customers/{customer_id}/service-history` | `MANAGER`, `FRONT_DESK` | Paginated requests of one customer, each with its jobs |
| `GET` | `/api/v1/devices/{device_id}/service-history` | `MANAGER`, `FRONT_DESK` | Paginated requests of one device, each with its jobs |

`search` on requests and jobs matches part of a request or job number, the customer's name, code or phone number, or the device's serial number/IMEI. Dates are UTC and apply to `requested_at` for requests and `received_at` for jobs.

### Role-Specific Staff Dashboards (`M3-07`, Mock Data Initially)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/v1/dashboards/manager` | `MANAGER` | Owner / Manager operational summary (`data_source: "mock"`) |
| `GET` | `/api/v1/dashboards/technician` | `TECHNICIAN` | Technician-scoped assigned jobs, appointments, and custody (`data_source: "mock"`) |
| `GET` | `/api/v1/dashboards/front-desk` | `FRONT_DESK` | Front Desk service intake counters and recent requests (`data_source: "mock"`) |

> **Governance note:** There are no customer login or public self-registration endpoints. SQLAlchemy ORM models and PostgreSQL repositories are implemented for the four finalized security/audit tables (`app_user`, `role`, `user_role`, `audit_log`), while the baseline Alembic migration (`M1-05`) and durable revocation/lockout schema additions remain under Team Lead governance.
