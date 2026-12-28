"""SQLAlchemy 2.x PostgreSQL repositories for `app_user`, `role`, `user_role`, and `audit_log`."""

import ipaddress
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import BusinessRuleError, ConflictError
from app.core.rbac import StaffRole
from app.models.security import AppUser, AuditLog, Role, UserRole
from app.repositories.staff_users import (
    AuditLogRecord,
    RoleRecord,
    SortDirection,
    StaffUserRecord,
    UserSortField,
)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _normalize_inet_ip(raw_ip: str | None) -> str | None:
    """Return a canonical IPv4/IPv6 string suitable for PostgreSQL INET, or None if invalid."""
    if not raw_ip:
        return None
    candidate = raw_ip.strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _role_to_record(model: Role) -> RoleRecord:
    return RoleRecord(
        role_id=model.role_id,
        role_name=StaffRole(model.role_name),
        description=model.description,
    )


def _user_to_record(model: AppUser) -> StaffUserRecord:
    assigned_roles = tuple(
        dict.fromkeys(
            StaffRole(ur.role.role_name)
            for ur in sorted(model.user_roles, key=lambda item: item.role.role_name)
            if ur.role is not None
        )
    )
    created_at = _ensure_utc(model.created_at) or datetime.now(UTC)
    return StaffUserRecord(
        user_id=model.user_id,
        full_name=model.full_name,
        email=model.email,
        username=model.username,
        password_hash=model.password_hash,
        phone=model.phone,
        is_active=model.is_active,
        roles=assigned_roles,
        created_at=created_at,
        last_login_at=_ensure_utc(model.last_login_at),
    )


def _audit_to_record(model: AuditLog) -> AuditLogRecord:
    created_at = _ensure_utc(model.created_at) or datetime.now(UTC)
    return AuditLogRecord(
        audit_log_id=model.audit_log_id,
        actor_user_id=model.actor_user_id,
        action_type=model.action_type,
        entity_type=model.entity_type,
        entity_id=model.entity_id,
        old_values=dict(model.old_values) if isinstance(model.old_values, dict) else None,
        new_values=dict(model.new_values) if isinstance(model.new_values, dict) else None,
        ip_address=str(model.ip_address) if model.ip_address is not None else None,
        created_at=created_at,
    )


class SqlAlchemyRoleRepository:
    """PostgreSQL SQLAlchemy repository for the `role` table."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def list_roles(self) -> list[RoleRecord]:
        stmt = select(Role).order_by(Role.role_name.asc())
        rows = self._db.scalars(stmt).all()
        return [_role_to_record(row) for row in rows]

    def get_by_name(self, role_name: StaffRole) -> RoleRecord | None:
        stmt = select(Role).where(Role.role_name == role_name.value)
        row = self._db.scalar(stmt)
        return _role_to_record(row) if row is not None else None

    def ensure_role(self, role_name: StaffRole, description: str) -> RoleRecord:
        existing = self.get_by_name(role_name)
        if existing is not None:
            return existing

        row = Role(role_name=role_name.value, description=description)
        self._db.add(row)
        try:
            self._db.commit()
        except IntegrityError:
            self._db.rollback()
            concurrent = self.get_by_name(role_name)
            if concurrent is not None:
                return concurrent
            raise
        self._db.refresh(row)
        return _role_to_record(row)


class SqlAlchemyStaffUserRepository:
    """PostgreSQL SQLAlchemy repository for `app_user` and `user_role`."""

    _SORT_COLUMNS = {
        "created_at": AppUser.created_at,
        "username": func.lower(AppUser.username),
        "email": func.lower(AppUser.email),
        "full_name": func.lower(AppUser.full_name),
        "last_login_at": AppUser.last_login_at,
    }

    def __init__(self, db: Session) -> None:
        self._db = db

    def _base_user_query(self) -> Any:
        return select(AppUser).options(selectinload(AppUser.user_roles).selectinload(UserRole.role))

    def _fetch_role_models(self, roles: Sequence[StaffRole]) -> list[Role]:
        deduped = list(dict.fromkeys(StaffRole(role) for role in roles))
        if not deduped:
            return []
        stmt = select(Role).where(Role.role_name.in_([r.value for r in deduped]))
        found = {StaffRole(row.role_name): row for row in self._db.scalars(stmt).all()}
        missing = [r.value for r in deduped if r not in found]
        if missing:
            raise BusinessRuleError(
                f"Role '{missing[0]}' is not configured in the role catalog.",
                code="UNCONFIGURED_ROLE",
            )
        return [found[r] for r in deduped]

    def get_by_id(self, user_id: uuid.UUID) -> StaffUserRecord | None:
        stmt = self._base_user_query().where(AppUser.user_id == user_id)
        row = self._db.scalar(stmt)
        return _user_to_record(row) if row is not None else None

    def get_by_identifier(self, identifier: str) -> StaffUserRecord | None:
        normalized = identifier.strip().lower()
        if not normalized:
            return None
        stmt = self._base_user_query().where(
            or_(
                func.lower(AppUser.username) == normalized,
                func.lower(AppUser.email) == normalized,
            )
        )
        row = self._db.scalar(stmt)
        return _user_to_record(row) if row is not None else None

    def get_by_username(self, username: str) -> StaffUserRecord | None:
        normalized = username.strip().lower()
        stmt = self._base_user_query().where(func.lower(AppUser.username) == normalized)
        row = self._db.scalar(stmt)
        return _user_to_record(row) if row is not None else None

    def get_by_email(self, email: str) -> StaffUserRecord | None:
        normalized = email.strip().lower()
        stmt = self._base_user_query().where(func.lower(AppUser.email) == normalized)
        row = self._db.scalar(stmt)
        return _user_to_record(row) if row is not None else None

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
        role_models = self._fetch_role_models(roles)

        if self.get_by_username(normalized_username) is not None:
            raise ConflictError(
                "A staff account with this username already exists.",
                code="DUPLICATE_USERNAME",
            )
        if self.get_by_email(normalized_email) is not None:
            raise ConflictError(
                "A staff account with this email already exists.",
                code="DUPLICATE_EMAIL",
            )

        user_row = AppUser(
            full_name=full_name.strip(),
            email=normalized_email,
            username=normalized_username,
            password_hash=password_hash,
            phone=phone.strip() if isinstance(phone, str) and phone.strip() else None,
            is_active=is_active,
        )
        self._db.add(user_row)
        self._db.flush()

        for role_row in role_models:
            self._db.add(UserRole(user_id=user_row.user_id, role_id=role_row.role_id))

        try:
            self._db.commit()
        except IntegrityError as exc:
            self._db.rollback()
            err_msg = str(exc.orig).lower() if exc.orig is not None else ""
            if "email" in err_msg:
                raise ConflictError(
                    "A staff account with this email already exists.",
                    code="DUPLICATE_EMAIL",
                ) from exc
            raise ConflictError(
                "A staff account with this username already exists.",
                code="DUPLICATE_USERNAME",
            ) from exc

        loaded = self.get_by_id(user_row.user_id)
        if loaded is None:
            raise RuntimeError("Newly created staff user could not be reloaded.")
        return loaded

    def update_last_login(
        self,
        user_id: uuid.UUID,
        logged_in_at: datetime,
    ) -> StaffUserRecord | None:
        stmt = self._base_user_query().where(AppUser.user_id == user_id)
        row = self._db.scalar(stmt)
        if row is None:
            return None
        row.last_login_at = logged_in_at.astimezone(UTC)
        self._db.commit()
        return _user_to_record(row)

    def set_active_status(self, user_id: uuid.UUID, is_active: bool) -> StaffUserRecord | None:
        stmt = self._base_user_query().where(AppUser.user_id == user_id)
        row = self._db.scalar(stmt)
        if row is None:
            return None
        row.is_active = is_active
        self._db.commit()
        return _user_to_record(row)

    def set_roles(
        self,
        user_id: uuid.UUID,
        roles: Sequence[StaffRole],
    ) -> StaffUserRecord | None:
        row = self._db.scalar(select(AppUser).where(AppUser.user_id == user_id))
        if row is None:
            return None
        role_models = self._fetch_role_models(roles)

        self._db.execute(delete(UserRole).where(UserRole.user_id == user_id))
        self._db.flush()
        for role_row in role_models:
            self._db.add(UserRole(user_id=user_id, role_id=role_row.role_id))
        self._db.commit()
        self._db.expire_all()
        return self.get_by_id(user_id)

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
        filters = []
        if is_active is not None:
            filters.append(AppUser.is_active.is_(is_active))
        if role is not None:
            role_exists = (
                select(UserRole.user_id)
                .join(Role, UserRole.role_id == Role.role_id)
                .where(UserRole.user_id == AppUser.user_id, Role.role_name == role.value)
                .exists()
            )
            filters.append(role_exists)
        if search:
            term = search.strip().lower()
            if term:
                pattern = f"%{term}%"
                filters.append(
                    or_(
                        func.lower(AppUser.full_name).like(pattern),
                        func.lower(AppUser.username).like(pattern),
                        func.lower(AppUser.email).like(pattern),
                    )
                )

        count_stmt = select(func.count(AppUser.user_id))
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self._db.scalar(count_stmt) or 0)

        sort_col = self._SORT_COLUMNS[sort_by]
        order_expr = sort_col.desc() if sort_order == "desc" else sort_col.asc()
        data_stmt = self._base_user_query()
        if filters:
            data_stmt = data_stmt.where(*filters)
        data_stmt = (
            data_stmt.order_by(order_expr, AppUser.user_id.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = self._db.scalars(data_stmt).all()
        return [_user_to_record(row) for row in rows], total


class SqlAlchemyAuditLogRepository:
    """Append-only PostgreSQL SQLAlchemy repository for `audit_log`."""

    def __init__(self, db: Session) -> None:
        self._db = db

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
        row = AuditLog(
            actor_user_id=actor_user_id,
            action_type=action_type,
            entity_type=entity_type,
            entity_id=entity_id,
            old_values=dict(old_values) if old_values is not None else None,
            new_values=dict(new_values) if new_values is not None else None,
            ip_address=_normalize_inet_ip(ip_address),
        )
        self._db.add(row)
        if commit:
            self._db.commit()
        else:
            self._db.flush()
        self._db.refresh(row)
        return _audit_to_record(row)

    def list_entries(
        self,
        *,
        actor_user_id: uuid.UUID | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        limit: int = 50,
    ) -> list[AuditLogRecord]:
        stmt = select(AuditLog)
        if actor_user_id is not None:
            stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
        if entity_type is not None:
            stmt = stmt.where(AuditLog.entity_type == entity_type)
        if entity_id is not None:
            stmt = stmt.where(AuditLog.entity_id == entity_id)
        stmt = stmt.order_by(AuditLog.created_at.desc()).limit(limit)
        rows = self._db.scalars(stmt).all()
        return [_audit_to_record(row) for row in rows]
