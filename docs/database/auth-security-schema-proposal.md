# PostgreSQL Security Schema Proposal — Durable JWT Revocation & Shared Account Lockout

> **Status:** **PROPOSAL — Awaiting Team Lead (`M1`) Schema Approval & Migration.**
> Per project governance, **no ORM models, database tables, or Alembic migrations** have been created for the objects proposed below. The backend currently enforces fail-closed `UnconfiguredTokenRevocationStore("database")` and `UnconfiguredFailedLoginTracker("database")` guardrails in `staging` and `production` until the Team Lead approves this schema and delivers the migration alongside or after `M1-05`.

---

## 1. Architectural Decisions Applied

1. **PostgreSQL-only durable state (No Redis):** All durable authentication security state lives in PostgreSQL 17. Redis is explicitly excluded from the project architecture.
2. **Finalized M3 tables already modeled (Option B):** `app_user`, `role`, `user_role`, and `audit_log` are modeled in `backend/app/models/security.py` strictly matching `docs/database/schema-baseline.md` and `docs/development/silverline-serviceflow-database-design.md`. The Team Lead owns the baseline Alembic migration (`M1-05`) and role seeding.
3. **IP rate limiting belongs at the edge:** Per-IP login throttling in `staging`/`production` is enforced by the reverse proxy / API gateway; FastAPI trusts `X-Forwarded-For` only from explicitly configured `TRUSTED_PROXY_IPS`.
4. **Shared account-level failed-login tracking belongs in PostgreSQL:** Multiple FastAPI workers/replicas must observe a single consistent account lockout state.
5. **Unique JWT `jti` + monotonic revocation generation:** Individual logout revokes a specific UUID `jti`; account deactivation, password reset, or role privilege downgrade bumps a non-resetting monotonic generation counter so previously issued tokens can never become valid again across workers or restarts (preventing same-second race conditions and generation-reset bypasses).

---

## 2. Proposed PostgreSQL 17 Schema Additions

All identifiers follow `docs/database/schema-baseline.md` naming conventions (`pk_`, `fk_`, `uq_`, `ck_`, `idx_`, `UUID`, `TIMESTAMPTZ`).

### 2.1 Table `revoked_jwt_token` (Durable Per-Token Revocation)

Stores revoked JWT IDs (`jti`) until their natural expiration (`expires_at`), enabling cross-worker logout and emergency token invalidation.

```sql
CREATE TABLE revoked_jwt_token (
    jti UUID NOT NULL,
    user_id UUID NOT NULL,
    reason VARCHAR(30) NOT NULL,
    revoked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL,
    CONSTRAINT pk_revoked_jwt_token PRIMARY KEY (jti),
    CONSTRAINT fk_revoked_jwt_token_user_id_app_user
        FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE,
    CONSTRAINT ck_revoked_jwt_token_reason_allowed
        CHECK (reason IN ('LOGOUT', 'DEACTIVATED', 'PASSWORD_CHANGE', 'ADMIN_REVOKED')),
    CONSTRAINT ck_revoked_jwt_token_expires_after_revoked
        CHECK (expires_at >= revoked_at)
);

CREATE INDEX idx_revoked_jwt_token_expires_at
    ON revoked_jwt_token (expires_at);

CREATE INDEX idx_revoked_jwt_token_user_id
    ON revoked_jwt_token (user_id);
```

- **Hot-path lookup:** `SELECT 1 FROM revoked_jwt_token WHERE jti = :jti AND expires_at > NOW()` (PK lookup on `jti`, O(1)).
- **Cleanup:** Periodic scheduled DELETE (`DELETE FROM revoked_jwt_token WHERE expires_at <= NOW()`) keeps the table tiny without ever affecting non-expired tokens.

### 2.2 Non-Resetting Token Generation Counter (Two Options for Team Lead Selection)

To invalidate all previously issued tokens for a user atomically (e.g., on deactivation, role downgrade, or password reset) without sub-second timestamp races or generation resets:

#### Option A (Recommended — Additive Column on `app_user`)

```sql
ALTER TABLE app_user
    ADD COLUMN token_generation BIGINT NOT NULL DEFAULT 0,
    ADD CONSTRAINT ck_app_user_token_generation_non_negative
        CHECK (token_generation >= 0);
```

- **Why recommended:** Zero extra joins when loading `app_user` during login or `get_current_user`; atomic `UPDATE app_user SET token_generation = token_generation + 1 WHERE user_id = :user_id RETURNING token_generation`.
- **Invariant:** `token_generation` is strictly monotonic and **never resets** to `0`.

#### Option B (Alternative — Separate 1:1 Table `user_token_state`)

If `app_user` must remain strictly frozen after `M1-05`:

```sql
CREATE TABLE user_token_state (
    user_id UUID NOT NULL,
    token_generation BIGINT NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT pk_user_token_state PRIMARY KEY (user_id),
    CONSTRAINT fk_user_token_state_user_id_app_user
        FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE,
    CONSTRAINT ck_user_token_state_generation_non_negative
        CHECK (token_generation >= 0)
);
```

### 2.3 Table `auth_account_lockout` (Shared Account-Level Failed-Login Tracking)

Tracks consecutive failed authentication attempts per `app_user` across all backend workers without introducing Redis.

```sql
CREATE TABLE auth_account_lockout (
    user_id UUID NOT NULL,
    failed_attempt_count SMALLINT NOT NULL DEFAULT 0,
    window_started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    locked_until TIMESTAMPTZ NULL,
    last_failed_at TIMESTAMPTZ NULL,
    last_failed_ip INET NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT pk_auth_account_lockout PRIMARY KEY (user_id),
    CONSTRAINT fk_auth_account_lockout_user_id_app_user
        FOREIGN KEY (user_id) REFERENCES app_user (user_id) ON DELETE CASCADE,
    CONSTRAINT ck_auth_account_lockout_failed_attempt_count_non_negative
        CHECK (failed_attempt_count >= 0)
);

CREATE INDEX idx_auth_account_lockout_locked_until
    ON auth_account_lockout (locked_until)
    WHERE locked_until IS NOT NULL;
```

- **Pre-Argon2 check:** Before running Argon2 verification, check `locked_until > NOW()` for the resolved `user_id`; if locked, immediately return HTTP `429 ACCOUNT_TEMPORARILY_LOCKED` with `Retry-After` (protecting CPU/memory from credential stuffing).
- **On failed password:** Atomic `INSERT ... ON CONFLICT (user_id) DO UPDATE` resets the window if `window_started_at` has expired, increments `failed_attempt_count`, and sets `locked_until = NOW() + make_interval(secs => :lockout_seconds)` once `failed_attempt_count >= :max_attempts`.
- **On successful login:** Reset `failed_attempt_count = 0`, `locked_until = NULL`, `updated_at = NOW()`.
- **No PII/secret leakage:** Stores only `user_id`, numeric counts, timestamps, and validated `INET` IP; never stores submitted passwords or raw usernames.

---

## 3. Backend Readiness Once Approved

The backend protocols (`TokenRevocationStore` and `FailedLoginTracker` in `backend/app/core/security.py`) and configuration flags (`TOKEN_REVOCATION_BACKEND=database`, `FAILED_LOGIN_BACKEND=database`) are already implemented and wired into `AuthService` and `StaffUserAdminService`. Once Team Lead approves this proposal and applies the migration:

1. Add SQLAlchemy ORM models for the approved objects in `backend/app/models/security.py`.
2. Implement `SqlAlchemyTokenRevocationStore` and `SqlAlchemyFailedLoginTracker` behind the existing protocols.
3. Bind them in `backend/app/api/dependencies.py` when `token_revocation_backend == "database"` / `failed_login_backend == "database"`.
4. Add PostgreSQL integration tests covering cross-session revocation, non-resetting generation bumps, and concurrent failed-login lockouts.

---

## 4. Team Lead Sign-Off Checklist

- [ ] Approve `revoked_jwt_token` table DDL and retention/cleanup policy.
- [ ] Select **Option A** (`app_user.token_generation`) or **Option B** (`user_token_state`) for monotonic token generation tracking.
- [ ] Approve `auth_account_lockout` table DDL for shared account-level failed-login tracking.
- [ ] Schedule migration creation under Team Lead schema ownership (`M1-05` or follow-up security migration).
