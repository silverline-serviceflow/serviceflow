"""Internal staff authentication endpoints (/api/v1/auth/*)."""

from fastapi import APIRouter, Request, status

from app.api.dependencies import (
    AuthServiceDep,
    CurrentTokenClaimsDep,
    CurrentUserDep,
    LoginRateLimiterDep,
    SettingsDep,
)
from app.core.security import resolve_client_ip
from app.schemas.auth import (
    LogoutResponse,
    StaffLoginRequest,
    StaffUserSummary,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/login",
    response_model=TokenResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate an internal staff account",
)
def login_staff(
    payload: StaffLoginRequest,
    request: Request,
    settings: SettingsDep,
    rate_limiter: LoginRateLimiterDep,
    auth_service: AuthServiceDep,
) -> TokenResponse:
    """Authenticate an active internal staff user and return a signed Bearer JWT."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    if settings.auth_login_rate_limit_enabled:
        rate_limiter.check_ip_limit(client_key=client_ip)
        account_key = auth_service.resolve_rate_limit_account_key(payload.username)
        rate_limiter.check_and_record(client_key=client_ip, account_key=account_key)

    user, issued_token = auth_service.authenticate(
        identifier=payload.username,
        password=payload.password,
        client_ip=client_ip,
    )
    return TokenResponse(
        access_token=issued_token.access_token,
        token_type=issued_token.token_type,
        expires_in=issued_token.expires_in,
        expires_at=issued_token.expires_at,
        user=StaffUserSummary.from_record(user),
    )


@router.get(
    "/me",
    response_model=StaffUserSummary,
    status_code=status.HTTP_200_OK,
    summary="Retrieve the currently authenticated staff user",
)
def get_current_staff_user(current_user: CurrentUserDep) -> StaffUserSummary:
    """Return the active staff user profile for the presented Bearer token."""
    return StaffUserSummary.from_record(current_user)


@router.post(
    "/logout",
    response_model=LogoutResponse,
    status_code=status.HTTP_200_OK,
    summary="Invalidate the current staff access token",
)
def logout_staff(
    request: Request,
    settings: SettingsDep,
    _current_user: CurrentUserDep,
    claims: CurrentTokenClaimsDep,
    auth_service: AuthServiceDep,
) -> LogoutResponse:
    """Revoke the active Bearer access token so it cannot be reused."""
    client_ip = resolve_client_ip(
        peer_host=request.client.host if request.client is not None else None,
        x_forwarded_for=request.headers.get("x-forwarded-for"),
        trusted_proxy_cidrs=settings.trusted_proxy_ips,
    )
    auth_service.logout(claims, client_ip=client_ip)
    return LogoutResponse(detail="Successfully logged out.", revoked=True)
