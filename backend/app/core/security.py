"""Password hashing, Argon2 concurrency control, JWT handling, revocation, and rate limiting."""

import ipaddress
import logging
import math
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal, Protocol

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.core.exceptions import (
    ServiceUnavailableError,
    TooManyRequestsError,
    UnauthorizedError,
)
from app.core.rbac import StaffRole

logger = logging.getLogger(__name__)

MAX_PASSWORD_LENGTH = 128

_PASSWORD_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)

# Precomputed static Argon2id hash with identical (m=65536, t=3, p=4) parameters so the first
# unknown-username login does not incur a cold-start double-Argon2 timing spike (M-5).
_STATIC_DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=4$teE3lo62vHLrDvseeEaU/Q$"
    "eLt3wDCkw2D1F1GM9gD41tQAnBSrMt0P3VMolT/u9T8"
)


class Argon2ConcurrencyLimiter:
    """Bounded semaphore preventing concurrent Argon2id calls from exhausting process memory."""

    def __init__(
        self,
        *,
        max_concurrency: int = 4,
        acquire_timeout_seconds: float = 2.0,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1.")
        if acquire_timeout_seconds <= 0:
            raise ValueError("acquire_timeout_seconds must be positive.")
        self._max_concurrency = max_concurrency
        self._acquire_timeout_seconds = acquire_timeout_seconds
        self._semaphore = threading.BoundedSemaphore(max_concurrency)

    @property
    def max_concurrency(self) -> int:
        return self._max_concurrency

    @property
    def acquire_timeout_seconds(self) -> float:
        return self._acquire_timeout_seconds

    @contextmanager
    def acquire(self) -> Iterator[None]:
        acquired = self._semaphore.acquire(timeout=self._acquire_timeout_seconds)
        if not acquired:
            retry_after = max(1, math.ceil(self._acquire_timeout_seconds))
            logger.warning(
                "Argon2 concurrency limit reached (max_concurrency=%d).",
                self._max_concurrency,
            )
            raise ServiceUnavailableError(
                message="Authentication service is temporarily busy. Please retry shortly.",
                code="AUTH_BUSY",
                headers={"Retry-After": str(retry_after)},
            )
        try:
            yield
        finally:
            self._semaphore.release()


_argon2_limiter = Argon2ConcurrencyLimiter(max_concurrency=4, acquire_timeout_seconds=2.0)


def configure_argon2_limiter(
    *,
    max_concurrency: int,
    acquire_timeout_seconds: float,
) -> Argon2ConcurrencyLimiter:
    """Configure the process-wide Argon2 concurrency limiter from application settings."""
    global _argon2_limiter
    _argon2_limiter = Argon2ConcurrencyLimiter(
        max_concurrency=max_concurrency,
        acquire_timeout_seconds=acquire_timeout_seconds,
    )
    return _argon2_limiter


def get_argon2_limiter() -> Argon2ConcurrencyLimiter:
    """Return the active Argon2 concurrency limiter."""
    return _argon2_limiter


def hash_password(
    plain_password: str,
    *,
    limiter: Argon2ConcurrencyLimiter | None = None,
) -> str:
    """Hash a non-empty bounded-length staff password using Argon2id."""
    if not plain_password or not plain_password.strip():
        raise ValueError("Password must not be empty.")
    if len(plain_password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"Password must not exceed {MAX_PASSWORD_LENGTH} characters.")
    active_limiter = limiter or _argon2_limiter
    with active_limiter.acquire():
        return _PASSWORD_HASHER.hash(plain_password)


def verify_password(
    plain_password: str,
    password_hash: str,
    *,
    limiter: Argon2ConcurrencyLimiter | None = None,
) -> bool:
    """Verify a plaintext password against a stored Argon2id hash safely."""
    if not plain_password or not password_hash or len(plain_password) > MAX_PASSWORD_LENGTH:
        return False
    active_limiter = limiter or _argon2_limiter
    with active_limiter.acquire():
        try:
            return _PASSWORD_HASHER.verify(password_hash, plain_password)
        except (VerifyMismatchError, InvalidHashError, VerificationError):
            return False


def verify_password_constant_time_dummy(
    plain_password: str,
    *,
    limiter: Argon2ConcurrencyLimiter | None = None,
) -> None:
    """Execute a dummy Argon2id check when an account is not found to mitigate timing leaks."""
    candidate = (plain_password or "dummy")[:MAX_PASSWORD_LENGTH]
    verify_password(candidate, _STATIC_DUMMY_PASSWORD_HASH, limiter=limiter)


def password_needs_rehash(password_hash: str) -> bool:
    """Return True when an existing hash should be upgraded to current Argon2id parameters."""
    try:
        return _PASSWORD_HASHER.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


@dataclass(frozen=True, slots=True)
class IssuedToken:
    """Signed JWT access token returned on successful staff authentication."""

    access_token: str
    token_type: Literal["bearer"]
    expires_in: int
    expires_at: datetime
    jti: str


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Validated claims extracted from a signed staff JWT access token."""

    sub: uuid.UUID
    jti: str
    roles: tuple[StaffRole, ...]
    iat: datetime
    exp: datetime
    iss: str
    aud: str
    token_type: Literal["access"]
    token_generation: int = 0


def create_access_token(
    *,
    user_id: uuid.UUID,
    roles: Sequence[StaffRole],
    settings: Settings,
    token_generation: int = 0,
    expires_delta: timedelta | None = None,
    now: datetime | None = None,
) -> IssuedToken:
    """Create a signed JWT access token bound to a staff user, roles, and token generation."""
    if token_generation < 0:
        raise ValueError("token_generation must be non-negative.")
    normalized_roles = [StaffRole(role).value for role in dict.fromkeys(roles)]
    if not normalized_roles:
        raise ValueError("Access token must include at least one approved role.")

    issued_at = (now or datetime.now(UTC)).astimezone(UTC)
    lifetime = (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.jwt_access_token_expire_minutes)
    )
    if lifetime.total_seconds() <= 0:
        raise ValueError("Access token lifetime must be positive.")

    expires_at = issued_at + lifetime
    jti = str(uuid.uuid4())

    payload = {
        "sub": str(user_id),
        "jti": jti,
        "roles": normalized_roles,
        "token_type": "access",
        "tgen": token_generation,
        "iat": int(issued_at.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    encoded = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return IssuedToken(
        access_token=encoded,
        token_type="bearer",
        expires_in=int(lifetime.total_seconds()),
        expires_at=expires_at,
        jti=jti,
    )


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Decode and strictly validate a signed staff JWT access token."""
    if not token or not token.strip():
        raise UnauthorizedError("Authentication required.", code="AUTHENTICATION_REQUIRED")

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={
                "require": [
                    "sub",
                    "jti",
                    "iat",
                    "exp",
                    "iss",
                    "aud",
                    "token_type",
                    "tgen",
                ]
            },
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Access token has expired.", code="TOKEN_EXPIRED") from exc
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError(
            "Invalid authentication credentials.",
            code="INVALID_TOKEN",
        ) from exc

    if payload.get("token_type") != "access":
        raise UnauthorizedError("Invalid authentication credentials.", code="INVALID_TOKEN")

    raw_sub = payload.get("sub")
    raw_jti = payload.get("jti")
    raw_roles = payload.get("roles")
    raw_iat = payload.get("iat")
    raw_exp = payload.get("exp")
    raw_iss = payload.get("iss")
    raw_aud = payload.get("aud")
    raw_tgen = payload.get("tgen")

    if (
        not isinstance(raw_sub, str)
        or not isinstance(raw_jti, str)
        or not raw_jti.strip()
        or not isinstance(raw_roles, list)
        or len(raw_roles) == 0
        or isinstance(raw_iat, bool)
        or isinstance(raw_exp, bool)
        or not isinstance(raw_iat, (int, float))
        or not isinstance(raw_exp, (int, float))
        or not isinstance(raw_iss, str)
        or not isinstance(raw_aud, str)
        or isinstance(raw_tgen, bool)
        or not isinstance(raw_tgen, int)
        or raw_tgen < 0
    ):
        raise UnauthorizedError("Invalid authentication credentials.", code="INVALID_TOKEN")

    try:
        user_id = uuid.UUID(raw_sub)
        uuid.UUID(raw_jti)
        parsed_roles = tuple(StaffRole(role) for role in raw_roles)
    except ValueError as exc:
        raise UnauthorizedError(
            "Invalid authentication credentials.",
            code="INVALID_TOKEN",
        ) from exc

    return AccessTokenClaims(
        sub=user_id,
        jti=raw_jti,
        roles=parsed_roles,
        iat=datetime.fromtimestamp(raw_iat, tz=UTC),
        exp=datetime.fromtimestamp(raw_exp, tz=UTC),
        iss=raw_iss,
        aud=raw_aud,
        token_type="access",
        token_generation=raw_tgen,
    )


class TokenRevocationStore(Protocol):
    """Contract for JWT logout/revocation tracking (PostgreSQL in staging/production)."""

    def revoke_token(self, jti: str, expires_at: datetime) -> None:
        """Record a token identifier as revoked until its natural expiration."""

    def is_token_revoked(self, jti: str) -> bool:
        """Return True if the token identifier has been revoked."""

    def get_user_token_generation(self, user_id: uuid.UUID) -> int:
        """Return the current valid token generation counter for a user."""

    def revoke_user_tokens(self, user_id: uuid.UUID, revoked_at: datetime | None = None) -> int:
        """Invalidate all existing tokens for a user by advancing their generation counter."""

    def is_user_token_revoked(
        self,
        user_id: uuid.UUID,
        issued_at: datetime,
        *,
        token_generation: int = 0,
    ) -> bool:
        """Return True if a user's token predates a user-level revocation event."""


class UnconfiguredTokenRevocationStore:
    """Fail-closed placeholder when a durable revocation backend is required but not provisioned."""

    _CLIENT_MESSAGE = "Authentication service is temporarily unavailable."

    def __init__(self, backend_name: str) -> None:
        self._backend_name = backend_name

    def _fail(self) -> None:
        logger.error(
            "Configured durable token revocation backend '%s' is not yet provisioned.",
            self._backend_name,
        )
        raise ServiceUnavailableError(
            message=self._CLIENT_MESSAGE,
            code="AUTH_SERVICE_UNAVAILABLE",
        )

    def revoke_token(self, jti: str, expires_at: datetime) -> None:
        self._fail()

    def is_token_revoked(self, jti: str) -> bool:
        self._fail()
        return True

    def get_user_token_generation(self, user_id: uuid.UUID) -> int:
        self._fail()
        return 0

    def revoke_user_tokens(self, user_id: uuid.UUID, revoked_at: datetime | None = None) -> int:
        self._fail()
        return 0

    def is_user_token_revoked(
        self,
        user_id: uuid.UUID,
        issued_at: datetime,
        *,
        token_generation: int = 0,
    ) -> bool:
        self._fail()
        return True


class InMemoryTokenRevocationStore:
    """Bounded, fail-closed in-memory token revocation store for single-process dev/test only.

    Design guarantees (N-1):
    - Per-user token generations are NEVER TTL-pruned and NEVER evicted so a previously revoked
      token can never become valid again via generation-number reuse.
    - Only genuinely expired JTIs (`exp <= now`) are pruned.
    - When `max_entries` is exhausted for a new unexpired JTI or a new user generation, the
      store fails closed with HTTP 503 (`REVOCATION_STORE_CAPACITY_EXCEEDED`) instead of
      silently evicting active revocation records.

    Limitations:
    - State is process-local only and does NOT persist across restarts or multiple workers.
    - Staging and production deployments MUST use the approved PostgreSQL revocation backend.
    """

    _CAPACITY_CLIENT_MESSAGE = "Authentication service is temporarily unavailable."

    def __init__(self, *, max_entries: int = 10_000) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1.")
        self._lock = threading.Lock()
        self._max_entries = max_entries
        self._revoked_jtis: dict[str, datetime] = {}
        self._user_generations: dict[uuid.UUID, int] = {}

    def _prune_expired_jtis_locked(self, now: datetime) -> None:
        expired_jtis = [jti for jti, exp in self._revoked_jtis.items() if exp <= now]
        for jti in expired_jtis:
            del self._revoked_jtis[jti]

    def revoke_token(self, jti: str, expires_at: datetime) -> None:
        now = datetime.now(UTC)
        exp_utc = expires_at.astimezone(UTC)
        with self._lock:
            self._prune_expired_jtis_locked(now)
            if exp_utc <= now:
                return
            if jti not in self._revoked_jtis and len(self._revoked_jtis) >= self._max_entries:
                logger.error(
                    "In-memory JTI revocation store exhausted (max_entries=%d); failing closed.",
                    self._max_entries,
                )
                raise ServiceUnavailableError(
                    message=self._CAPACITY_CLIENT_MESSAGE,
                    code="REVOCATION_STORE_CAPACITY_EXCEEDED",
                )
            self._revoked_jtis[jti] = exp_utc

    def is_token_revoked(self, jti: str) -> bool:
        now = datetime.now(UTC)
        with self._lock:
            self._prune_expired_jtis_locked(now)
            exp = self._revoked_jtis.get(jti)
            return exp is not None and exp > now

    def get_user_token_generation(self, user_id: uuid.UUID) -> int:
        with self._lock:
            return self._user_generations.get(user_id, 0)

    def revoke_user_tokens(self, user_id: uuid.UUID, revoked_at: datetime | None = None) -> int:
        del revoked_at  # Monotonic generations eliminate wall-clock / sub-second truncation races.
        with self._lock:
            if (
                user_id not in self._user_generations
                and len(self._user_generations) >= self._max_entries
            ):
                logger.error(
                    "In-memory user generation store exhausted (max_entries=%d); failing closed.",
                    self._max_entries,
                )
                raise ServiceUnavailableError(
                    message=self._CAPACITY_CLIENT_MESSAGE,
                    code="REVOCATION_STORE_CAPACITY_EXCEEDED",
                )
            new_gen = self._user_generations.get(user_id, 0) + 1
            self._user_generations[user_id] = new_gen
            return new_gen

    def is_user_token_revoked(
        self,
        user_id: uuid.UUID,
        issued_at: datetime,
        *,
        token_generation: int = 0,
    ) -> bool:
        del issued_at
        with self._lock:
            current_gen = self._user_generations.get(user_id, 0)
            return token_generation < current_gen

    def clear(self) -> None:
        """Remove all revocation entries (intended for test isolation)."""
        with self._lock:
            self._revoked_jtis.clear()
            self._user_generations.clear()


def resolve_client_ip(
    *,
    peer_host: str | None,
    x_forwarded_for: str | None,
    trusted_proxy_cidrs: Sequence[str],
) -> str:
    """Resolve the client IP without trusting arbitrary X-Forwarded-For headers (N-3).

    Only parses X-Forwarded-For when `peer_host` belongs to an explicitly configured
    `trusted_proxy_cidrs` network. Walks right-to-left to select the rightmost untrusted
    valid IP address, defeating client-spoofed left-side X-Forwarded-For entries.
    """
    normalized_peer = (peer_host or "").strip() or "unknown"
    if not trusted_proxy_cidrs or not x_forwarded_for:
        return normalized_peer

    try:
        peer_ip = ipaddress.ip_address(normalized_peer)
    except ValueError:
        return normalized_peer

    trusted_networks = [ipaddress.ip_network(cidr, strict=False) for cidr in trusted_proxy_cidrs]
    if not any(peer_ip in net for net in trusted_networks):
        return normalized_peer

    raw_hops = [hop.strip() for hop in x_forwarded_for.split(",") if hop.strip()]
    if not raw_hops:
        return normalized_peer

    parsed_hops: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for hop in raw_hops:
        try:
            parsed_hops.append(ipaddress.ip_address(hop))
        except ValueError:
            return normalized_peer

    for candidate in reversed(parsed_hops):
        if not any(candidate in net for net in trusted_networks):
            return str(candidate)

    return str(parsed_hops[0])


class LoginRateLimiter(Protocol):
    """Contract for throttling repeated staff login attempts."""

    def check_ip_limit(self, *, client_key: str) -> None:
        """Reject requests from a client IP that has already exhausted its spray budget."""

    def check_and_record(self, *, client_key: str, account_key: str) -> None:
        """Enforce IP and (IP, account) rate limits and record the attempt."""


class InMemoryLoginRateLimiter:
    """Bounded, fail-safe process-local sliding-window rate limiter (dev/test / single-worker).

    Design (N-3):
    - Enforces a per-`(client_ip, canonical_account)` limit (`max_attempts`) so an attacker
      from one IP cannot globally lock out a legitimate staff user logging in from another IP,
      while collapsing username/email aliases of the same account into a single bucket.
    - Enforces a per-`client_ip` spray limit (`max_ip_attempts`) across all accounts.
    - Never silently evicts active rate-limit buckets; when `max_buckets` is reached after
      pruning expired buckets, fails closed with HTTP 429 (`RATE_LIMIT_EXCEEDED`).

    Limitations:
    - State is process-local only and NOT shared across multiple Uvicorn/Gunicorn workers or
      containers. IP-based login rate limiting in staging/production is handled by the
      reverse proxy / API gateway; shared account-level failed-login tracking uses PostgreSQL.
    """

    def __init__(
        self,
        *,
        max_attempts: int = 10,
        max_ip_attempts: int = 20,
        window_seconds: int = 60,
        max_buckets: int = 10_000,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if max_attempts < 1 or max_ip_attempts < 1:
            raise ValueError("Rate-limit attempt thresholds must be at least 1.")
        if window_seconds < 1:
            raise ValueError("window_seconds must be at least 1.")
        if max_buckets < 2:
            raise ValueError("max_buckets must be at least 2.")
        self._lock = threading.Lock()
        self._max_attempts = max_attempts
        self._max_ip_attempts = max_ip_attempts
        self._window_seconds = window_seconds
        self._max_buckets = max_buckets
        self._clock = clock or time.monotonic
        self._buckets: dict[str, deque[float]] = {}

    def _prune_bucket_locked(self, bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def _prune_stale_buckets_locked(self, cutoff: float) -> None:
        empty_keys = []
        for key, bucket in self._buckets.items():
            self._prune_bucket_locked(bucket, cutoff)
            if not bucket:
                empty_keys.append(key)
        for key in empty_keys:
            del self._buckets[key]

    def _raise_rate_limited(self, *, retry_after: int, reason: str) -> None:
        logger.warning("Staff login rate limit triggered (%s).", reason)
        raise TooManyRequestsError(
            message="Too many login attempts. Please try again later.",
            code="RATE_LIMIT_EXCEEDED",
            headers={"Retry-After": str(max(1, retry_after))},
        )

    def check_ip_limit(self, *, client_key: str) -> None:
        now = self._clock()
        cutoff = now - self._window_seconds
        normalized_client = client_key.strip() or "unknown"
        ip_key = f"ip:{normalized_client}"

        with self._lock:
            bucket = self._buckets.get(ip_key)
            if bucket is None:
                return
            self._prune_bucket_locked(bucket, cutoff)
            if not bucket:
                del self._buckets[ip_key]
                return
            if len(bucket) >= self._max_ip_attempts:
                retry_after = math.ceil(self._window_seconds - (now - bucket[0]))
                self._raise_rate_limited(retry_after=retry_after, reason="ip_limit")

    def check_and_record(self, *, client_key: str, account_key: str) -> None:
        now = self._clock()
        cutoff = now - self._window_seconds
        normalized_client = client_key.strip() or "unknown"
        normalized_account = account_key.strip().lower() or "unknown"
        ip_key = f"ip:{normalized_client}"
        pair_key = f"pair:{normalized_client}:{normalized_account}"
        checks = (
            (ip_key, self._max_ip_attempts, "ip_limit"),
            (pair_key, self._max_attempts, "pair"),
        )

        with self._lock:
            for key, limit, reason in checks:
                bucket = self._buckets.get(key)
                if bucket is not None:
                    self._prune_bucket_locked(bucket, cutoff)
                    if not bucket:
                        del self._buckets[key]
                    elif len(bucket) >= limit:
                        retry_after = math.ceil(self._window_seconds - (now - bucket[0]))
                        self._raise_rate_limited(retry_after=retry_after, reason=reason)

            new_keys_needed = sum(1 for key in (ip_key, pair_key) if key not in self._buckets)
            if new_keys_needed > 0 and len(self._buckets) + new_keys_needed > self._max_buckets:
                self._prune_stale_buckets_locked(cutoff)
                if len(self._buckets) + new_keys_needed > self._max_buckets:
                    self._raise_rate_limited(
                        retry_after=self._window_seconds,
                        reason="bucket_capacity_exhausted",
                    )

            for key in (ip_key, pair_key):
                bucket = self._buckets.get(key)
                if bucket is None:
                    bucket = deque()
                    self._buckets[key] = bucket
                bucket.append(now)

    def clear(self) -> None:
        """Reset all tracked login attempts (intended for test isolation)."""
        with self._lock:
            self._buckets.clear()


class FailedLoginTracker(Protocol):
    """Contract for shared account-level failed-login tracking (PostgreSQL in staging/prod)."""

    def check_locked(self, *, account_key: str) -> None:
        """Raise TooManyRequestsError if the account is currently in a failed-login cooldown."""

    def record_failure(self, *, account_key: str, client_ip: str | None = None) -> int:
        """Record a failed login attempt and activate cooldown if threshold is reached."""

    def clear_failures(self, *, account_key: str) -> None:
        """Clear accumulated failed-login state after a successful authentication."""


class UnconfiguredFailedLoginTracker:
    """Fail-closed placeholder until Team Lead approves the PostgreSQL failed-login table."""

    _CLIENT_MESSAGE = "Authentication service is temporarily unavailable."

    def __init__(self, backend_name: str) -> None:
        self._backend_name = backend_name

    def _fail(self) -> None:
        logger.error(
            "Configured shared failed-login backend '%s' is not yet provisioned.",
            self._backend_name,
        )
        raise ServiceUnavailableError(
            message=self._CLIENT_MESSAGE,
            code="AUTH_SERVICE_UNAVAILABLE",
        )

    def check_locked(self, *, account_key: str) -> None:
        self._fail()

    def record_failure(self, *, account_key: str, client_ip: str | None = None) -> int:
        self._fail()
        return 0

    def clear_failures(self, *, account_key: str) -> None:
        self._fail()


@dataclass(slots=True)
class _AccountFailureState:
    attempts: deque[float]
    locked_until: float | None = None


class InMemoryFailedLoginTracker:
    """Bounded in-memory account-level failed-login tracker for development/test only.

    Staging and production deployments MUST use the approved PostgreSQL failed-login table
    (`FAILED_LOGIN_BACKEND=database`) so account cooldowns are shared across all workers.
    """

    def __init__(
        self,
        *,
        max_attempts: int = 5,
        window_seconds: int = 900,
        lockout_seconds: int = 300,
        max_entries: int = 10_000,
        clock: Callable[[], float] | None = None,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1.")
        if window_seconds < 1 or lockout_seconds < 1:
            raise ValueError("window_seconds and lockout_seconds must be at least 1.")
        if max_entries < 1:
            raise ValueError("max_entries must be at least 1.")
        self._lock = threading.Lock()
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds
        self._lockout_seconds = lockout_seconds
        self._max_entries = max_entries
        self._clock = clock or time.monotonic
        self._states: dict[str, _AccountFailureState] = {}

    def _prune_stale_locked(self, now: float) -> None:
        cutoff = now - self._window_seconds
        stale_keys = []
        for key, state in self._states.items():
            while state.attempts and state.attempts[0] <= cutoff:
                state.attempts.popleft()
            if state.locked_until is not None and state.locked_until <= now:
                state.locked_until = None
            if not state.attempts and state.locked_until is None:
                stale_keys.append(key)
        for key in stale_keys:
            del self._states[key]

    def check_locked(self, *, account_key: str) -> None:
        now = self._clock()
        normalized = account_key.strip().lower() or "unknown"
        with self._lock:
            state = self._states.get(normalized)
            if state is None:
                return
            if state.locked_until is not None and state.locked_until > now:
                retry_after = max(1, math.ceil(state.locked_until - now))
                logger.warning("Account login temporarily locked due to repeated failures.")
                raise TooManyRequestsError(
                    message="Too many failed login attempts. Please try again later.",
                    code="ACCOUNT_TEMPORARILY_LOCKED",
                    headers={"Retry-After": str(retry_after)},
                )
            if state.locked_until is not None and state.locked_until <= now:
                state.locked_until = None

    def record_failure(self, *, account_key: str, client_ip: str | None = None) -> int:
        del client_ip
        now = self._clock()
        cutoff = now - self._window_seconds
        normalized = account_key.strip().lower() or "unknown"
        with self._lock:
            if normalized not in self._states and len(self._states) >= self._max_entries:
                self._prune_stale_locked(now)
                if len(self._states) >= self._max_entries:
                    logger.warning(
                        "In-memory failed-login tracker reached capacity (%d); failing safe.",
                        self._max_entries,
                    )
                    raise TooManyRequestsError(
                        message="Too many failed login attempts. Please try again later.",
                        code="ACCOUNT_TEMPORARILY_LOCKED",
                        headers={"Retry-After": str(self._lockout_seconds)},
                    )
            state = self._states.get(normalized)
            if state is None:
                state = _AccountFailureState(attempts=deque())
                self._states[normalized] = state
            while state.attempts and state.attempts[0] <= cutoff:
                state.attempts.popleft()
            state.attempts.append(now)
            count = len(state.attempts)
            if count >= self._max_attempts:
                state.locked_until = now + self._lockout_seconds
            return count

    def clear_failures(self, *, account_key: str) -> None:
        normalized = account_key.strip().lower() or "unknown"
        with self._lock:
            self._states.pop(normalized, None)

    def clear(self) -> None:
        """Reset all tracked failed-login states (intended for test isolation)."""
        with self._lock:
            self._states.clear()


_DEFAULT_TOKEN_REVOCATION_STORE = InMemoryTokenRevocationStore()
_DEFAULT_LOGIN_RATE_LIMITER = InMemoryLoginRateLimiter()
_DEFAULT_FAILED_LOGIN_TRACKER = InMemoryFailedLoginTracker()


def configure_token_revocation_store(*, max_entries: int) -> InMemoryTokenRevocationStore:
    """Configure the process-wide in-memory revocation store bounds (dev/test)."""
    global _DEFAULT_TOKEN_REVOCATION_STORE
    _DEFAULT_TOKEN_REVOCATION_STORE = InMemoryTokenRevocationStore(max_entries=max_entries)
    return _DEFAULT_TOKEN_REVOCATION_STORE


def configure_login_rate_limiter(
    *,
    max_attempts: int,
    max_ip_attempts: int = 20,
    window_seconds: int,
    max_buckets: int = 10_000,
) -> InMemoryLoginRateLimiter:
    """Configure the process-wide login rate limiter from application settings."""
    global _DEFAULT_LOGIN_RATE_LIMITER
    _DEFAULT_LOGIN_RATE_LIMITER = InMemoryLoginRateLimiter(
        max_attempts=max_attempts,
        max_ip_attempts=max_ip_attempts,
        window_seconds=window_seconds,
        max_buckets=max_buckets,
    )
    return _DEFAULT_LOGIN_RATE_LIMITER


def configure_failed_login_tracker(
    *,
    max_attempts: int,
    window_seconds: int,
    lockout_seconds: int,
) -> InMemoryFailedLoginTracker:
    """Configure the process-wide in-memory failed-login tracker (dev/test)."""
    global _DEFAULT_FAILED_LOGIN_TRACKER
    _DEFAULT_FAILED_LOGIN_TRACKER = InMemoryFailedLoginTracker(
        max_attempts=max_attempts,
        window_seconds=window_seconds,
        lockout_seconds=lockout_seconds,
    )
    return _DEFAULT_FAILED_LOGIN_TRACKER


def get_token_revocation_store() -> TokenRevocationStore:
    """Return the process-wide default in-memory token revocation store (dev/test)."""
    return _DEFAULT_TOKEN_REVOCATION_STORE


def get_login_rate_limiter() -> LoginRateLimiter:
    """Return the process-wide default login rate limiter (process-local)."""
    return _DEFAULT_LOGIN_RATE_LIMITER


def get_failed_login_tracker() -> FailedLoginTracker:
    """Return the process-wide default in-memory failed-login tracker (dev/test)."""
    return _DEFAULT_FAILED_LOGIN_TRACKER
