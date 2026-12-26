"""Staff authentication business logic (login, current-user resolution, logout)."""

import logging
from datetime import UTC, datetime

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError
from app.core.security import (
    AccessTokenClaims,
    IssuedToken,
    TokenRevocationStore,
    create_access_token,
    decode_access_token,
    verify_password,
    verify_password_constant_time_dummy,
)
from app.repositories.staff_users import StaffUserRecord, StaffUserRepository

logger = logging.getLogger(__name__)

_GENERIC_LOGIN_ERROR = "Invalid username or password."


class AuthService:
    """Coordinates internal staff authentication, token verification, and logout."""

    def __init__(
        self,
        user_repo: StaffUserRepository,
        revocation_store: TokenRevocationStore,
        settings: Settings,
    ) -> None:
        self._user_repo = user_repo
        self._revocation_store = revocation_store
        self._settings = settings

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
    ) -> tuple[StaffUserRecord, IssuedToken]:
        """Verify staff credentials and issue a signed JWT access token.

        Uses a uniform 401 error for unknown accounts, wrong passwords, and inactive
        accounts to prevent staff-account enumeration.
        """
        user = self._user_repo.get_by_identifier(identifier)
        if user is None:
            verify_password_constant_time_dummy(password)
            logger.warning("Staff login failed: invalid credentials.")
            raise UnauthorizedError(_GENERIC_LOGIN_ERROR, code="INVALID_CREDENTIALS")

        password_valid = verify_password(password, user.password_hash)
        if not password_valid or not user.is_active or not user.roles:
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

        token_generation = self._revocation_store.get_user_token_generation(updated_user.user_id)
        issued_token = create_access_token(
            user_id=updated_user.user_id,
            roles=updated_user.roles,
            settings=self._settings,
            token_generation=token_generation,
            now=now,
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

    def logout(self, claims: AccessTokenClaims) -> None:
        """Invalidate the presented access token until its natural expiration."""
        self._revocation_store.revoke_token(claims.jti, claims.exp)
        logger.info("Staff access token revoked for user_id=%s.", claims.sub)
