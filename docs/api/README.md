# API Documentation

- Base URL (local): `http://localhost:8000`
- Versioned prefix: `/api/v1` (emits `X-API-Version: v1`)
- Interactive OpenAPI docs (development/test): `http://localhost:8000/docs`

## Documentation Index

- [conventions.md](conventions.md) — Shared success responses, error envelopes, pagination, sorting, filtering, versioning, and deprecation standards (`M3-06`).
- [authorization-matrix.md](authorization-matrix.md) — Three-role RBAC permission matrix and FastAPI dependency usage (`M3-04`).
- [dashboard-reporting-contract.md](dashboard-reporting-contract.md) — Proposed role-based dashboard & reporting API contract pending M1/M2 sign-off and M1-09/M4–M6 dependencies (`M3-07`).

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
| `POST` | `/api/v1/auth/login` | Public (staff-only) | Authenticate active staff account and issue signed Bearer JWT |
| `GET` | `/api/v1/auth/me` | Bearer JWT | Retrieve current active staff user profile |
| `POST` | `/api/v1/auth/logout` | Bearer JWT | Revoke current access token |

### Staff User & Role Administration (`M3-05`, `OWNER_MANAGER` only)
| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/users` | `OWNER_MANAGER` | Create internal staff account |
| `GET` | `/api/v1/users` | `OWNER_MANAGER` | Paginated, sorted, filtered staff user list |
| `GET` | `/api/v1/users/{user_id}` | `OWNER_MANAGER` | Retrieve staff user details |
| `PATCH` | `/api/v1/users/{user_id}/status` | `OWNER_MANAGER` | Activate or deactivate staff account |
| `PUT` | `/api/v1/users/{user_id}/roles` | `OWNER_MANAGER` | Assign approved roles (`OWNER_MANAGER`, `TECHNICIAN`, `FRONT_DESK`) |

> **Governance note:** There are no customer login or public self-registration endpoints. Staff user persistence currently runs behind repository protocols until `M1-05` delivers the approved PostgreSQL schema baseline.
