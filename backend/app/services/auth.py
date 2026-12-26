"""Staff authentication business logic (login, current-user resolution, logout, audit)."""

import logging
from datetime import UTC, datetime

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError
from app.core.security import (
    AccessTokenClaims,
    FailedLoginTracker,
    IssuedToken,
    TokenRevocationStore,
    create_access_token,
    decode_access_token,
    verify_password,
    verify_password_constant_time_dummy,
)
from app.repositories.staff_users import (
    AuditLogRepository,
    StaffUserRecord,
    StaffUserRepository,
)

logger = logging.getLogger(__name__)

_GENERIC_LOGIN_ERROR = "Invalid username or password."


class AuthService:
    """Coordinates internal staff authentication, failed-login tracking, audit logs, and logout."""

    def __init__(
        self,
        user_repo: StaffUserRepository,
        revocation_store: TokenRevocationStore,
        settings: Settings,
        *,
        failed_login_tracker: FailedLoginTracker | None = None,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._user_repo = user_repo
        self._revocation_store = revocation_store
        self._settings = settings
        self._failed_login_tracker = failed_login_tracker
        self._audit_repo = audit_repo

    def _audit(
        self,
        *,
        actor_user_id: object,
        action_type: str,
        entity_id: object = None,
        new_values: dict[str, object] | None = None,
        ip_address: str | None = None,
    ) -> None:
        if self._audit_repo is None:
            return
        self._audit_repo.record(
            actor_user_id=actor_user_id,  # type: ignore[arg-type]
            action_type=action_type,
            entity_type="app_user",
            entity_id=entity_id,  # type: ignore[arg-type]
            new_values=new_values,
            ip_address=ip_address,
        )

    def resolve_rate_limit_account_key(self, identifier: str) -> str:
        """Resolve username/email aliases of an account to one canonical rate-limit key (N-3)."""
        user = self._user_repo.get_by_identifier(identifier)
        if user is not None:
            return f"uid:{user.user_id}"
        return f"raw:{identifier.strip().lower()}"

    def authenticate(
        self,
        *,
        identifier: str,
        password: str,
        client_ip: str | None = None,
    ) -> tuple[StaffUserRecord, IssuedToken]:
        """Verify staff credentials, track failed attempts, audit events, and issue a JWT."""
        user = self._user_repo.get_by_identifier(identifier)
        account_key = (
            f"uid:{user.user_id}" if user is not None else f"raw:{identifier.strip().lower()}"
        )

        if self._failed_login_tracker is not None:
            self._failed_login_tracker.check_locked(account_key=account_key)

        if user is None:
            verify_password_constant_time_dummy(password)
            if self._failed_login_tracker is not None:
                self._failed_login_tracker.record_failure(
                    account_key=account_key,
                    client_ip=client_ip,
                )
            self._audit(
                actor_user_id=None,
                action_type="LOGIN_FAILED",
                entity_id=None,
                new_values={"reason": "invalid_credentials"},
                ip_address=client_ip,
            )
            logger.warning("Staff login failed: invalid credentials.")
            raise UnauthorizedError(_GENERIC_LOGIN_ERROR, code="INVALID_CREDENTIALS")

        password_valid = verify_password(password, user.password_hash)
        if not password_valid or not user.is_active or not user.roles:
            if self._failed_login_tracker is not None:
                self._failed_login_tracker.record_failure(
                    account_key=account_key,
                    client_ip=client_ip,
                )
            self._audit(
                actor_user_id=user.user_id,
                action_type="LOGIN_FAILED",
                entity_id=user.user_id,
                new_values={"is_active": user.is_active},
                ip_address=client_ip,
            )
            logger.warning(
                "Staff login rejected for user_id=%s (active=%s).",
                user.user_id,
                user.is_active,
            )
            raise UnauthorizedError(_GENERIC_LOGIN_ERROR, code="INVALID_CREDENTIALS")

        now = datetime.now(UTC)
        updated_user = self._user_repo.update_last_login(user.user_id, now)
        if updated_user is None or not updated_user.is_active or not updated_user.roles:
            logger.warning(
                "Staff login aborted: account unavailable during authentication (user_id=%s).",
                user.user_id,
            )
            raise UnauthorizedError(_GENERIC_LOGIN_ERROR, code="INVALID_CREDENTIALS")

        if self._failed_login_tracker is not None:
            self._failed_login_tracker.clear_failures(account_key=account_key)

        token_generation = self._revocation_store.get_user_token_generation(updated_user.user_id)
        issued_token = create_access_token(
            user_id=updated_user.user_id,
            roles=updated_user.roles,
            settings=self._settings,
            token_generation=token_generation,
            now=now,
        )
        self._audit(
            actor_user_id=updated_user.user_id,
            action_type="LOGIN_SUCCESS",
            entity_id=updated_user.user_id,
            new_values={"roles": [r.value for r in updated_user.roles]},
            ip_address=client_ip,
        )
        logger.info("Staff login succeeded for user_id=%s.", updated_user.user_id)
        return updated_user, issued_token

    def verify_bearer_token(self, token: str) -> AccessTokenClaims:
        """Decode a Bearer JWT and verify it has not been revoked."""
        claims = decode_access_token(token, self._settings)
        if self._revocation_store.is_token_revoked(
            claims.jti
        ) or self._revocation_store.is_user_token_revoked(
            claims.sub,
            claims.iat,
            token_generation=claims.token_generation,
        ):
            raise UnauthorizedError(
                "Access token has been revoked.",
                code="TOKEN_REVOKED",
            )
        return claims

    def resolve_active_user(self, claims: AccessTokenClaims) -> StaffUserRecord:
        """Load the current staff user from the repository and confirm active status and roles."""
        user = self._user_repo.get_by_id(claims.sub)
        if user is None:
            raise UnauthorizedError(
                "Invalid authentication credentials.",
                code="INVALID_TOKEN",
            )
        if not user.is_active:
            raise UnauthorizedError(
                "User account is inactive.",
                code="ACCOUNT_INACTIVE",
            )
        if not user.roles:
            raise UnauthorizedError(
                "User account has no assigned roles.",
                code="NO_ASSIGNED_ROLES",
            )
        return user

    def logout(self, claims: AccessTokenClaims, *, client_ip: str | None = None) -> None:
        """Invalidate the presented access token until its natural expiration."""
        self._revocation_store.revoke_token(claims.jti, claims.exp)
        self._audit(
            actor_user_id=claims.sub,
            action_type="LOGOUT",
            entity_id=claims.sub,
            ip_address=client_ip,
        )
        logger.info("Staff access token revoked for user_id=%s.", claims.sub)
