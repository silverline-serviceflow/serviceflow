# Silverline ServiceFlow — Staff Authentication & User Administration API Contract (`M3-03`, `M3-05`)

> **Audience:** M2 (Frontend), M1 (Architecture/Database), M4/M5/M6 (Backend Modules).
> **Base Prefix:** `/api/v1` (all responses carry `X-API-Version: v1` and `X-Request-ID`).

---

## 1. Security & Transport Rules

1. **Internal staff only:** There is **no** customer login, public registration, or customer role.
2. **Bearer token transport:** Authenticated requests must send:
   ```http
   Authorization: Bearer <access_token>
   ```
3. **Standard roles (`StaffRole`):**
   - `MANAGER` — display name: **"Owner / Manager"**
   - `TECHNICIAN` — display name: **"Technician"**
   - `FRONT_DESK` — display name: **"Front Desk Staff"**
4. **Multi-role accounts:** A staff member may hold one or more of the three approved roles (`roles: list[StaffRole]`). At least **one** active role is required to authenticate or access protected routes.
5. **No-cache enforcement:** Every response under `/api/v1/auth/*` (both success and error responses: `200`, `401`, `403`, `422`, `429`, `503`) includes:
   - `Cache-Control: no-store`
   - `Pragma: no-cache`
6. **Unique JWT `jti` & claims:** Signed JWTs include `sub` (staff `user_id` UUID), `jti` (unique UUID4), `gen` (monotonic revocation generation), `roles` (non-empty list of approved role codes), `iss`, `aud`, `iat`, `nbf`, `exp`, and `type: "access"`.

> **Cross-Team Action Item for M2 (Frontend):**
> Update `frontend/src/constants/navigation.ts` (and any role union types) from `OWNER_MANAGER` to the canonical Team Lead role code `MANAGER`, while keeping the UI display label **"Owner / Manager"**. M3 has intentionally left `frontend/` untouched per repository boundaries.

---

## 2. Authentication Endpoints (`/api/v1/auth/*`)

### 2.1 `POST /api/v1/auth/login`

Authenticate an active internal staff user by username **or** email (case-insensitive).

**Request Body (`application/json`):**
```json
{
  "username": "manager.user",
  "password": "<staff-password>"
}
```

**Success Response (`200 OK`):**
```json
{
  "access_token": "<signed-jwt>",
  "token_type": "bearer",
  "expires_in": 1800,
  "expires_at": "2026-12-26T20:30:00Z",
  "user": {
    "user_id": "2c2b6d90-2a4a-4cf0-91fd-66974f524c10",
    "full_name": "Amal Perera",
    "email": "amal@silverline.lk",
    "username": "manager.user",
    "phone": "+94770000001",
    "is_active": true,
    "roles": ["MANAGER"],
    "created_at": "2026-12-26T10:15:00Z",
    "last_login_at": "2026-12-26T20:00:00Z"
  }
}
```

**Error Responses (all include `Cache-Control: no-store`, `Pragma: no-cache`):**
- `401 INVALID_CREDENTIALS` (`WWW-Authenticate: Bearer`) — Unknown account, wrong password, inactive account, or account with no assigned roles (identical generic message prevents account enumeration).
- `422 VALIDATION_ERROR` — Blank username/password or unexpected extra fields.
- `429 RATE_LIMIT_EXCEEDED` (`Retry-After`) — Per-IP or per-(IP, account) rate limit exceeded.
- `429 ACCOUNT_TEMPORARILY_LOCKED` (`Retry-After`) — Account-level failed-login cooldown active.
- `503 AUTH_BUSY` (`Retry-After`) — Argon2id concurrency slots saturated.
- `503 AUTH_SERVICE_UNAVAILABLE` — Durable PostgreSQL revocation or failed-login backend not yet configured.

---

### 2.2 `GET /api/v1/auth/me`

Return the live profile and current assigned roles of the authenticated active staff user.

**Headers:** `Authorization: Bearer <access_token>`

**Success Response (`200 OK`):**
```json
{
  "user_id": "2c2b6d90-2a4a-4cf0-91fd-66974f524c10",
  "full_name": "Amal Perera",
  "email": "amal@silverline.lk",
  "username": "manager.user",
  "phone": "+94770000001",
  "is_active": true,
  "roles": ["MANAGER", "TECHNICIAN"],
  "created_at": "2026-12-26T10:15:00Z",
  "last_login_at": "2026-12-26T20:00:00Z"
}
```

**Error Responses (`WWW-Authenticate: Bearer` on all `401`):**
- `401 AUTHENTICATION_REQUIRED` — Missing Authorization header.
- `401 INVALID_TOKEN` — Malformed header, bad signature, invalid `jti`, or missing claims.
- `401 TOKEN_EXPIRED` — Access token past `exp`.
- `401 TOKEN_REVOKED` — Token was logged out or invalidated by deactivation/role downgrade.
- `401 ACCOUNT_INACTIVE` — User account deactivated or has zero assigned roles.

---

### 2.3 `POST /api/v1/auth/logout`

Revoke the active Bearer access token by its unique `jti` so it cannot be reused.

**Headers:** `Authorization: Bearer <access_token>`

**Success Response (`200 OK`):**
```json
{
  "detail": "Successfully logged out.",
  "revoked": true
}
```

---

## 3. Staff User & Role Administration Endpoints (`/api/v1/users/*`)

All endpoints under `/api/v1/users/*` require the `MANAGER` role (`users:manage` / `roles:assign`). Non-managers receive `403 INSUFFICIENT_PERMISSIONS`.

| Method | Path | Success | Purpose |
|---|---|---|---|
| `GET` | `/api/v1/users/roles` | `200 OK` | List the three approved roles (`MANAGER`, `TECHNICIAN`, `FRONT_DESK`) with display names and descriptions |
| `POST` | `/api/v1/users` | `201 Created` | Create an internal staff account with one or more approved roles; enforces case-insensitive username/email uniqueness (`409 DUPLICATE_USERNAME` / `DUPLICATE_EMAIL`) and password complexity |
| `GET` | `/api/v1/users` | `200 OK` | Paginated (`page`, `page_size`), sorted (`sort_by`, `sort_order`), filtered (`is_active`, `role`, `search`) staff directory (`PaginatedResponse[StaffUserSummary]`) |
| `GET` | `/api/v1/users/{user_id}` | `200 OK` | Retrieve a single staff user (`404 USER_NOT_FOUND`) |
| `PATCH` | `/api/v1/users/{user_id}/status` | `200 OK` | Activate/deactivate staff account (`{"is_active": false}`); revokes active tokens on deactivation; blocks self-deactivation (`422 SELF_DEACTIVATION_FORBIDDEN`) |
| `PUT` | `/api/v1/users/{user_id}/roles` | `200 OK` | Replace staff user's assigned roles (`{"roles": ["MANAGER", "TECHNICIAN"]}`); requires at least one valid role; blocks self-demotion from `MANAGER` (`422 SELF_MANAGER_REMOVAL_FORBIDDEN`); revokes existing tokens on privilege removal |

---

## 4. Audit Logging Guarantees

Authentication and staff administration events are written to the append-only `audit_log` table (`LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGOUT`, `USER_CREATED`, `USER_STATUS_UPDATED`, `USER_ROLES_UPDATED`) recording `actor_user_id`, `entity_type`, `entity_id`, sanitized `old_values`/`new_values`, and trusted-proxy-resolved `ip_address`. Plaintext passwords, Argon2 hashes, JWT secrets, and access tokens are **never** written to `audit_log` or application logs.
