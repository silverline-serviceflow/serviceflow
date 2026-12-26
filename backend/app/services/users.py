"""Business logic for internal staff account and role administration (M3-05)."""

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import cast
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.core.rbac import StaffRole
from app.core.security import TokenRevocationStore, hash_password
from app.repositories.staff_users import (
    AuditLogRepository,
    RoleRecord,
    RoleRepository,
    SortDirection,
    StaffUserRecord,
    StaffUserRepository,
    UserSortField,
)

logger = logging.getLogger(__name__)


class StaffUserAdminService:
    """Manager-only operations for creating, viewing, activating, and assigning roles to staff."""

    def __init__(
        self,
        user_repo: StaffUserRepository,
        role_repo: RoleRepository,
        revocation_store: TokenRevocationStore,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._user_repo = user_repo
        self._role_repo = role_repo
        self._revocation_store = revocation_store
        self._audit_repo = audit_repo

    def _validate_configured_roles(self, roles: Sequence[StaffRole]) -> tuple[StaffRole, ...]:
        deduped = tuple(dict.fromkeys(roles))
        if not deduped:
            raise BusinessRuleError(
                "At least one approved staff role must be assigned.",
                code="EMPTY_ROLE_ASSIGNMENT",
            )
        for role in deduped:
            if self._role_repo.get_by_name(role) is None:
                raise BusinessRuleError(
                    f"Role '{role.value}' is not configured in the role catalog.",
                    code="UNCONFIGURED_ROLE",
                )
        return deduped

    def list_available_roles(self) -> list[RoleRecord]:
        """Return the three configured staff roles."""
        return self._role_repo.list_roles()

    def create_staff_user(
        self,
        *,
        actor: StaffUserRecord,
        full_name: str,
        email: str,
        username: str,
        password: str,
        phone: str | None,
        roles: Sequence[StaffRole],
        is_active: bool = True,
        client_ip: str | None = None,
    ) -> StaffUserRecord:
        """Create a new internal staff account with Argon2id password hash and valid roles."""
        validated_roles = self._validate_configured_roles(roles)

        if self._user_repo.get_by_username(username) is not None:
            raise ConflictError(
                "A staff account with this username already exists.",
                code="DUPLICATE_USERNAME",
            )
        if self._user_repo.get_by_email(email) is not None:
            raise ConflictError(
                "A staff account with this email already exists.",
                code="DUPLICATE_EMAIL",
            )

        password_hash = hash_password(password)
        created = self._user_repo.create(
            full_name=full_name,
            email=email,
            username=username,
            password_hash=password_hash,
            phone=phone,
            roles=validated_roles,
            is_active=is_active,
        )
        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="USER_CREATED",
                entity_type="app_user",
                entity_id=created.user_id,
                new_values={
                    "username": created.username,
                    "email": created.email,
                    "roles": [r.value for r in created.roles],
                    "is_active": created.is_active,
                },
                ip_address=client_ip,
            )
        logger.info(
            "Staff user created: target_user_id=%s actor_user_id=%s roles=%s",
            created.user_id,
            actor.user_id,
            [r.value for r in created.roles],
        )
        return created

    def list_staff_users(
        self,
        *,
        page: int,
        page_size: int,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        is_active: bool | None = None,
        role: StaffRole | None = None,
        search: str | None = None,
    ) -> tuple[list[StaffUserRecord], int]:
        """Return a paginated, sorted, and filtered list of internal staff accounts."""
        return self._user_repo.list_users(
            page=page,
            page_size=page_size,
            sort_by=cast(UserSortField, sort_by),
            sort_order=cast(SortDirection, sort_order),
            is_active=is_active,
            role=role,
            search=search,
        )

    def get_staff_user(self, user_id: UUID) -> StaffUserRecord:
        """Retrieve a single internal staff account by UUID."""
        user = self._user_repo.get_by_id(user_id)
        if user is None:
            raise NotFoundError("Staff user not found.", code="USER_NOT_FOUND")
        return user

    def update_account_status(
        self,
        *,
        actor: StaffUserRecord,
        target_user_id: UUID,
        is_active: bool,
        client_ip: str | None = None,
    ) -> StaffUserRecord:
        """Activate or deactivate a staff account, revoking active tokens on deactivation."""
        if not is_active and actor.user_id == target_user_id:
            raise BusinessRuleError(
                "Cannot deactivate your own manager account.",
                code="SELF_DEACTIVATION_FORBIDDEN",
            )

        previous = self._user_repo.get_by_id(target_user_id)
        if previous is None:
            raise NotFoundError("Staff user not found.", code="USER_NOT_FOUND")

        updated = self._user_repo.set_active_status(target_user_id, is_active)
        if updated is None:
            raise NotFoundError("Staff user not found.", code="USER_NOT_FOUND")

        if not is_active:
            self._revocation_store.revoke_user_tokens(target_user_id, revoked_at=datetime.now(UTC))

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="USER_STATUS_UPDATED",
                entity_type="app_user",
                entity_id=target_user_id,
                old_values={"is_active": previous.is_active},
                new_values={"is_active": updated.is_active},
                ip_address=client_ip,
            )

        logger.info(
            "Staff account status updated: target_user_id=%s is_active=%s actor_user_id=%s",
            target_user_id,
            is_active,
            actor.user_id,
        )
        return updated

    def update_user_roles(
        self,
        *,
        actor: StaffUserRecord,
        target_user_id: UUID,
        roles: Sequence[StaffRole],
        client_ip: str | None = None,
    ) -> StaffUserRecord:
        """Assign validated approved roles to a staff account."""
        validated_roles = self._validate_configured_roles(roles)

        if actor.user_id == target_user_id and StaffRole.MANAGER not in validated_roles:
            raise BusinessRuleError(
                "Cannot remove your own MANAGER role.",
                code="SELF_ROLE_LOCKOUT_FORBIDDEN",
            )

        previous = self._user_repo.get_by_id(target_user_id)
        if previous is None:
            raise NotFoundError("Staff user not found.", code="USER_NOT_FOUND")

        updated = self._user_repo.set_roles(target_user_id, validated_roles)
        if updated is None:
            raise NotFoundError("Staff user not found.", code="USER_NOT_FOUND")

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="USER_ROLES_UPDATED",
                entity_type="app_user",
                entity_id=target_user_id,
                old_values={"roles": [r.value for r in previous.roles]},
                new_values={"roles": [r.value for r in updated.roles]},
                ip_address=client_ip,
            )

        logger.info(
            "Staff roles updated: target_user_id=%s roles=%s actor_user_id=%s",
            target_user_id,
            [r.value for r in updated.roles],
            actor.user_id,
        )
        return updated
