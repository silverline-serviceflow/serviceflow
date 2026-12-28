"""Repository protocols and isolated adapters for staff user & role persistence.

Per project governance (M1-04 / M1-05), SQLAlchemy ORM tables and Alembic migrations for
`app_user`, `role`, and `user_role` must wait for the approved shared schema baseline.
Business services depend on these protocols so PostgreSQL repositories can be bound
without changing auth, RBAC, or user-administration APIs once M1-05 lands.
"""

import logging
import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from app.core.exceptions import ConflictError, ServiceUnavailableError
from app.core.rbac import STANDARD_ROLE_DEFINITIONS, StaffRole

logger = logging.getLogger(__name__)

_SAFE_UNCONFIGURED_CLIENT_MESSAGE = "Authentication service is temporarily unavailable."

UserSortField = Literal["created_at", "username", "email", "full_name", "last_login_at"]
SortDirection = Literal["asc", "desc"]


@dataclass(frozen=True, slots=True)
class RoleRecord:
    """Domain record mirroring the `role` table contract."""

    role_id: uuid.UUID
    role_name: StaffRole
    description: str | None


@dataclass(frozen=True, slots=True)
class AuditLogRecord:
    """Domain record mirroring the append-only `audit_log` table contract."""

    audit_log_id: uuid.UUID
    actor_user_id: uuid.UUID | None
    action_type: str
    entity_type: str
    entity_id: uuid.UUID | None
    old_values: dict[str, Any] | None
    new_values: dict[str, Any] | None
    ip_address: str | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class StaffUserRecord:
    """Domain record mirroring `app_user` + `user_role` without leaking password_hash."""

    user_id: uuid.UUID
    full_name: str
    email: str
    username: str
    password_hash: str = field(repr=False)
    phone: str | None
    is_active: bool
    roles: tuple[StaffRole, ...]
    created_at: datetime
    last_login_at: datetime | None = None


class RoleRepository(Protocol):
    """Persistence contract for the three approved application roles."""

    def list_roles(self) -> list[RoleRecord]:
        """Return all configured staff roles."""

    def get_by_name(self, role_name: StaffRole) -> RoleRecord | None:
        """Look up a role by its canonical enum name."""

    def ensure_role(self, role_name: StaffRole, description: str) -> RoleRecord:
        """Idempotently create or fetch a standard role."""


class AuditLogRepository(Protocol):
    """Append-only persistence contract for security and administrative audit logs."""

    def record(
        self,
        *,
        actor_user_id: uuid.UUID | None,
        action_type: str,
        entity_type: str,
        entity_id: uuid.UUID | None = None,
        old_values: dict[str, Any] | None = None,
        new_values: dict[str, Any] | None = None,
        ip_address: str | None = None,
        commit: bool = True,
    ) -> AuditLogRecord:
        """Persist a single append-only audit log entry without secrets."""

    def list_entries(
        self,
        *,
        actor_user_id: uuid.UUID | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[AuditLogRecord]:
        """Retrieve recent audit log entries ordered newest first."""


class StaffUserRepository(Protocol):
    """Persistence contract for internal staff accounts."""

    def get_by_id(self, user_id: uuid.UUID) -> StaffUserRecord | None:
        """Fetch a staff user by UUID."""

    def get_by_identifier(self, identifier: str) -> StaffUserRecord | None:
        """Fetch a staff user by case-insensitive username or email."""

    def get_by_username(self, username: str) -> StaffUserRecord | None:
        """Fetch a staff user by case-insensitive username."""

    def get_by_email(self, email: str) -> StaffUserRecord | None:
        """Fetch a staff user by case-insensitive email."""

    def create(
        self,
        *,
        full_name: str,
        email: str,
        username: str,
        password_hash: str,
        phone: str | None,
        roles: Sequence[StaffRole],
        is_active: bool = True,
    ) -> StaffUserRecord:
        """Persist a new staff user and enforce case-insensitive username/email uniqueness."""

    def update_last_login(
        self,
        user_id: uuid.UUID,
        logged_in_at: datetime,
    ) -> StaffUserRecord | None:
        """Update `last_login_at` after successful authentication."""

    def set_active_status(self, user_id: uuid.UUID, is_active: bool) -> StaffUserRecord | None:
        """Activate or deactivate a staff account."""

    def set_roles(
        self,
        user_id: uuid.UUID,
        roles: Sequence[StaffRole],
    ) -> StaffUserRecord | None:
        """Replace a staff user's assigned roles."""

    def list_users(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: UserSortField = "created_at",
        sort_order: SortDirection = "desc",
        is_active: bool | None = None,
        role: StaffRole | None = None,
        search: str | None = None,
    ) -> tuple[list[StaffUserRecord], int]:
        """Return a paginated, sorted, filtered slice of staff users and total count."""


class UnconfiguredAuditLogRepository:
    """Fail-closed placeholder if an audit repository is not configured."""

    def _fail(self) -> None:
        logger.error("Audit log repository is not configured.")
        raise ServiceUnavailableError(
            message=_SAFE_UNCONFIGURED_CLIENT_MESSAGE,
            code="AUTH_SERVICE_UNAVAILABLE",
        )

    def record(
        self,
        *,
        actor_user_id: uuid.UUID | None,
        action_type: str,
        entity_type: str,
        entity_id: uuid.UUID | None = None,
        old_values: dict[str, Any] | None = None,
        new_values: dict[str, Any] | None = None,
        ip_address: str | None = None,
        commit: bool = True,
    ) -> AuditLogRecord:
        self._fail()
        raise AssertionError("unreachable")

    def list_entries(
        self,
        *,
        actor_user_id: uuid.UUID | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[AuditLogRecord]:
        self._fail()
        return []


class InMemoryAuditLogRepository:
    """Thread-safe append-only in-memory AuditLogRepository for isolated unit/API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: list[AuditLogRecord] = []

    def record(
        self,
        *,
        actor_user_id: uuid.UUID | None,
        action_type: str,
        entity_type: str,
        entity_id: uuid.UUID | None = None,
        old_values: dict[str, Any] | None = None,
        new_values: dict[str, Any] | None = None,
        ip_address: str | None = None,
        commit: bool = True,
    ) -> AuditLogRecord:
        _ = commit
        entry = AuditLogRecord(
            audit_log_id=uuid.uuid4(),
            actor_user_id=actor_user_id,
            action_type=action_type,
            entity_type=entity_type,
            entity_id=entity_id,
            old_values=dict(old_values) if old_values is not None else None,
            new_values=dict(new_values) if new_values is not None else None,
            ip_address=ip_address,
            created_at=datetime.now(UTC),
        )
        with self._lock:
            self._entries.append(entry)
        return entry

    def list_entries(
        self,
        *,
        actor_user_id: uuid.UUID | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[AuditLogRecord]:
        with self._lock:
            results = list(reversed(self._entries))
        if actor_user_id is not None:
            results = [e for e in results if e.actor_user_id == actor_user_id]
        if entity_type is not None:
            results = [e for e in results if e.entity_type == entity_type]
        if entity_id is not None:
            results = [e for e in results if e.entity_id == entity_id]
        return results[:limit]


class UnconfiguredRoleRepository:
    """Fail-closed default until M1-05 creates the approved PostgreSQL role table."""

    def _fail(self) -> None:
        logger.error(
            "Role database table is not yet provisioned; awaiting approved schema baseline (M1-05)."
        )
        raise ServiceUnavailableError(
            message=_SAFE_UNCONFIGURED_CLIENT_MESSAGE,
            code="AUTH_SERVICE_UNAVAILABLE",
        )

    def list_roles(self) -> list[RoleRecord]:
        self._fail()
        return []

    def get_by_name(self, role_name: StaffRole) -> RoleRecord | None:
        self._fail()
        return None

    def ensure_role(self, role_name: StaffRole, description: str) -> RoleRecord:
        self._fail()
        raise AssertionError("unreachable")


class UnconfiguredStaffUserRepository:
    """Fail-closed default until M1-05 creates the approved PostgreSQL schema baseline."""

    def _fail(self) -> None:
        logger.error(
            "Staff user database tables are not yet provisioned; awaiting approved schema "
            "baseline (M1-05)."
        )
        raise ServiceUnavailableError(
            message=_SAFE_UNCONFIGURED_CLIENT_MESSAGE,
            code="AUTH_SERVICE_UNAVAILABLE",
        )

    def get_by_id(self, user_id: uuid.UUID) -> StaffUserRecord | None:
        self._fail()
        return None

    def get_by_identifier(self, identifier: str) -> StaffUserRecord | None:
        self._fail()
        return None

    def get_by_username(self, username: str) -> StaffUserRecord | None:
        self._fail()
        return None

    def get_by_email(self, email: str) -> StaffUserRecord | None:
        self._fail()
        return None

    def create(
        self,
        *,
        full_name: str,
        email: str,
        username: str,
        password_hash: str,
        phone: str | None,
        roles: Sequence[StaffRole],
        is_active: bool = True,
    ) -> StaffUserRecord:
        self._fail()
        raise AssertionError("unreachable")

    def update_last_login(
        self,
        user_id: uuid.UUID,
        logged_in_at: datetime,
    ) -> StaffUserRecord | None:
        self._fail()
        return None

    def set_active_status(self, user_id: uuid.UUID, is_active: bool) -> StaffUserRecord | None:
        self._fail()
        return None

    def set_roles(
        self,
        user_id: uuid.UUID,
        roles: Sequence[StaffRole],
    ) -> StaffUserRecord | None:
        self._fail()
        return None

    def list_users(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: UserSortField = "created_at",
        sort_order: SortDirection = "desc",
        is_active: bool | None = None,
        role: StaffRole | None = None,
        search: str | None = None,
    ) -> tuple[list[StaffUserRecord], int]:
        self._fail()
        return [], 0


class InMemoryRoleRepository:
    """Thread-safe in-memory RoleRepository for unit and API testing."""

    def __init__(self, *, preseed: bool = True) -> None:
        self._lock = threading.Lock()
        self._roles: dict[StaffRole, RoleRecord] = {}
        if preseed:
            for role_def in STANDARD_ROLE_DEFINITIONS:
                self.ensure_role(role_def.role_name, role_def.description)

    def list_roles(self) -> list[RoleRecord]:
        with self._lock:
            return list(self._roles.values())

    def get_by_name(self, role_name: StaffRole) -> RoleRecord | None:
        with self._lock:
            return self._roles.get(role_name)

    def ensure_role(self, role_name: StaffRole, description: str) -> RoleRecord:
        with self._lock:
            existing = self._roles.get(role_name)
            if existing is not None:
                return existing
            record = RoleRecord(
                role_id=uuid.uuid4(),
                role_name=role_name,
                description=description,
            )
            self._roles[role_name] = record
            return record


class InMemoryStaffUserRepository:
    """Thread-safe in-memory StaffUserRepository enforcing case-insensitive uniqueness."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._users: dict[uuid.UUID, StaffUserRecord] = {}
        self._by_username: dict[str, uuid.UUID] = {}
        self._by_email: dict[str, uuid.UUID] = {}

    def get_by_id(self, user_id: uuid.UUID) -> StaffUserRecord | None:
        with self._lock:
            return self._users.get(user_id)

    def get_by_identifier(self, identifier: str) -> StaffUserRecord | None:
        normalized = identifier.strip().lower()
        if not normalized:
            return None
        with self._lock:
            uid = self._by_username.get(normalized) or self._by_email.get(normalized)
            return self._users.get(uid) if uid is not None else None

    def get_by_username(self, username: str) -> StaffUserRecord | None:
        normalized = username.strip().lower()
        with self._lock:
            uid = self._by_username.get(normalized)
            return self._users.get(uid) if uid is not None else None

    def get_by_email(self, email: str) -> StaffUserRecord | None:
        normalized = email.strip().lower()
        with self._lock:
            uid = self._by_email.get(normalized)
            return self._users.get(uid) if uid is not None else None

    def create(
        self,
        *,
        full_name: str,
        email: str,
        username: str,
        password_hash: str,
        phone: str | None,
        roles: Sequence[StaffRole],
        is_active: bool = True,
    ) -> StaffUserRecord:
        normalized_email = email.strip().lower()
        normalized_username = username.strip().lower()
        deduped_roles = tuple(dict.fromkeys(StaffRole(role) for role in roles))

        with self._lock:
            if normalized_username in self._by_username:
                raise ConflictError(
                    "A staff account with this username already exists.",
                    code="DUPLICATE_USERNAME",
                )
            if normalized_email in self._by_email:
                raise ConflictError(
                    "A staff account with this email already exists.",
                    code="DUPLICATE_EMAIL",
                )

            user_id = uuid.uuid4()
            record = StaffUserRecord(
                user_id=user_id,
                full_name=full_name.strip(),
                email=normalized_email,
                username=normalized_username,
                password_hash=password_hash,
                phone=phone.strip() if isinstance(phone, str) and phone.strip() else None,
                is_active=is_active,
                roles=deduped_roles,
                created_at=datetime.now(UTC),
                last_login_at=None,
            )
            self._users[user_id] = record
            self._by_username[normalized_username] = user_id
            self._by_email[normalized_email] = user_id
            return record

    def update_last_login(
        self,
        user_id: uuid.UUID,
        logged_in_at: datetime,
    ) -> StaffUserRecord | None:
        with self._lock:
            existing = self._users.get(user_id)
            if existing is None:
                return None
            updated = replace(existing, last_login_at=logged_in_at.astimezone(UTC))
            self._users[user_id] = updated
            return updated

    def set_active_status(self, user_id: uuid.UUID, is_active: bool) -> StaffUserRecord | None:
        with self._lock:
            existing = self._users.get(user_id)
            if existing is None:
                return None
            updated = replace(existing, is_active=is_active)
            self._users[user_id] = updated
            return updated

    def set_roles(
        self,
        user_id: uuid.UUID,
        roles: Sequence[StaffRole],
    ) -> StaffUserRecord | None:
        deduped_roles = tuple(dict.fromkeys(StaffRole(role) for role in roles))
        with self._lock:
            existing = self._users.get(user_id)
            if existing is None:
                return None
            updated = replace(existing, roles=deduped_roles)
            self._users[user_id] = updated
            return updated

    def list_users(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: UserSortField = "created_at",
        sort_order: SortDirection = "desc",
        is_active: bool | None = None,
        role: StaffRole | None = None,
        search: str | None = None,
    ) -> tuple[list[StaffUserRecord], int]:
        with self._lock:
            records = list(self._users.values())

        if is_active is not None:
            records = [u for u in records if u.is_active is is_active]
        if role is not None:
            records = [u for u in records if role in u.roles]
        if search:
            term = search.strip().lower()
            if term:
                records = [
                    u
                    for u in records
                    if term in u.full_name.lower()
                    or term in u.username.lower()
                    or term in u.email.lower()
                ]

        reverse = sort_order == "desc"

        def sort_key(user: StaffUserRecord) -> tuple[int, object]:
            value = getattr(user, sort_by)
            if value is None:
                return (1, "")
            if isinstance(value, str):
                return (0, value.lower())
            return (0, value)

        records.sort(key=sort_key, reverse=reverse)
        total = len(records)
        offset = (page - 1) * page_size
        return records[offset : offset + page_size], total
