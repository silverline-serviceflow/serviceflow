"""Comprehensive tests for M3-03 Staff Account Authentication (KAN-205..KAN-211)."""

import base64
import json
import logging
import threading
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_audit_log_repository,
    get_failed_login_tracker_dep,
    get_login_rate_limiter_dep,
    get_role_repository,
    get_staff_user_repository,
    get_token_revocation_store_dep,
)
from app.core.config import Settings, get_settings
from app.core.exceptions import ForbiddenError, ServiceUnavailableError, UnauthorizedError
from app.core.rbac import StaffRole
from app.core.security import (
    _STATIC_DUMMY_PASSWORD_HASH,
    MAX_PASSWORD_LENGTH,
    Argon2ConcurrencyLimiter,
    InMemoryFailedLoginTracker,
    InMemoryLoginRateLimiter,
    InMemoryTokenRevocationStore,
    UnconfiguredTokenRevocationStore,
    create_access_token,
    decode_access_token,
    hash_password,
    password_needs_rehash,
    resolve_client_ip,
    verify_password,
    verify_password_constant_time_dummy,
)
from app.main import create_application
from app.repositories.staff_users import (
    InMemoryAuditLogRepository,
    InMemoryRoleRepository,
    InMemoryStaffUserRepository,
    StaffUserRecord,
    UnconfiguredRoleRepository,
    UnconfiguredStaffUserRepository,
)
from app.services import auth as auth_service_module
from app.services.auth import AuthService
from tests.conftest import TEST_JWT_SECRET, TEST_STAFF_PASSWORD


# ---------------------------------------------------------------------------
# KAN-205: Password hashing
# ---------------------------------------------------------------------------
def test_password_hashing_uses_argon2id_with_unique_salts() -> None:
    hash_one = hash_password("MyStrongStaffPass#1")
    hash_two = hash_password("MyStrongStaffPass#1")

    assert hash_one.startswith("$argon2id$")
    assert hash_one != hash_two
    assert "MyStrongStaffPass#1" not in hash_one
    assert verify_password("MyStrongStaffPass#1", hash_one) is True
    assert verify_password("MyStrongStaffPass#1", hash_two) is True
    assert verify_password("WrongPassword#1", hash_one) is False
    assert password_needs_rehash(hash_one) is False


@pytest.mark.parametrize("bad_password", ["", "   "])
def test_hash_password_rejects_empty_values(bad_password: str) -> None:
    with pytest.raises(ValueError, match="empty"):
        hash_password(bad_password)


def test_password_length_limits_enforced_inside_security_functions(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    oversized = "A" * (MAX_PASSWORD_LENGTH + 1)
    with pytest.raises(ValueError, match="exceed"):
        hash_password(oversized)

    valid_hash = hash_password("ValidStaffPass#1")
    assert verify_password(oversized, valid_hash) is False

    # Oversized input to dummy verifier caps cleanly without error.
    verify_password_constant_time_dummy(oversized)

    # Oversized password submitted to /login is rejected with 422 before Argon2 runs.
    argon_calls = 0

    def spy_verify(*_args: object, **_kwargs: object) -> bool:
        nonlocal argon_calls
        argon_calls += 1
        return False

    monkeypatch.setattr(auth_service_module, "verify_password", spy_verify)
    monkeypatch.setattr(auth_service_module, "verify_password_constant_time_dummy", spy_verify)

    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "manager.user", "password": oversized},
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "VALIDATION_ERROR"
    assert oversized not in resp.text
    assert argon_calls == 0


def test_static_dummy_password_hash_matches_active_argon2id_parameters() -> None:
    assert _STATIC_DUMMY_PASSWORD_HASH.startswith("$argon2id$v=19$m=65536,t=3,p=4$")
    assert password_needs_rehash(_STATIC_DUMMY_PASSWORD_HASH) is False
    assert verify_password("any-wrong-password", _STATIC_DUMMY_PASSWORD_HASH) is False


@pytest.mark.parametrize(
    ("plain", "stored_hash"),
    [
        ("", "$argon2id$invalid"),
        ("secret", ""),
        ("secret", "not-a-valid-argon2-hash"),
    ],
)
def test_verify_password_fails_closed_on_malformed_inputs(plain: str, stored_hash: str) -> None:
    assert verify_password(plain, stored_hash) is False


# ---------------------------------------------------------------------------
# KAN-207 & KAN-208: JWT access token issuance, signing, and expiry
# ---------------------------------------------------------------------------
def test_jwt_issue_and_decode_round_trip(test_settings: Settings) -> None:
    user_id = uuid.uuid4()
    issued = create_access_token(
        user_id=user_id,
        roles=[StaffRole.MANAGER],
        settings=test_settings,
    )
    second = create_access_token(
        user_id=user_id,
        roles=[StaffRole.MANAGER],
        settings=test_settings,
    )

    assert issued.token_type == "bearer"
    assert issued.expires_in == test_settings.jwt_access_token_expire_minutes * 60
    assert issued.jti != second.jti
    uuid.UUID(issued.jti)

    claims = decode_access_token(issued.access_token, test_settings)
    assert claims.sub == user_id
    assert claims.jti == issued.jti
    assert claims.roles == (StaffRole.MANAGER,)
    assert claims.iss == test_settings.jwt_issuer
    assert claims.aud == test_settings.jwt_audience
    assert claims.token_type == "access"
    assert int((claims.exp - claims.iat).total_seconds()) == issued.expires_in


def test_jwt_rejects_expired_token(test_settings: Settings) -> None:
    past = datetime.now(UTC) - timedelta(hours=2)
    issued = create_access_token(
        user_id=uuid.uuid4(),
        roles=[StaffRole.TECHNICIAN],
        settings=test_settings,
        expires_delta=timedelta(minutes=5),
        now=past,
    )

    with pytest.raises(UnauthorizedError) as exc_info:
        decode_access_token(issued.access_token, test_settings)

    assert exc_info.value.status_code == 401
    assert exc_info.value.code == "TOKEN_EXPIRED"
    assert exc_info.value.headers == {"WWW-Authenticate": "Bearer"}


def test_jwt_rejects_wrong_secret_issuer_audience_and_tampered_payload(
    test_settings: Settings,
) -> None:
    user_id = uuid.uuid4()
    issued = create_access_token(
        user_id=user_id,
        roles=[StaffRole.FRONT_DESK],
        settings=test_settings,
    )

    # Wrong secret
    other_secret_settings = test_settings.model_copy(
        update={"jwt_secret_key": "DifferentSigningKey_0123456789_ABCDEFGH!"}
    )
    with pytest.raises(UnauthorizedError) as wrong_secret:
        decode_access_token(issued.access_token, other_secret_settings)
    assert wrong_secret.value.code == "INVALID_TOKEN"

    # Wrong issuer
    other_iss_settings = test_settings.model_copy(update={"jwt_issuer": "other-issuer"})
    with pytest.raises(UnauthorizedError) as wrong_iss:
        decode_access_token(issued.access_token, other_iss_settings)
    assert wrong_iss.value.code == "INVALID_TOKEN"

    # Wrong audience
    other_aud_settings = test_settings.model_copy(update={"jwt_audience": "other-audience"})
    with pytest.raises(UnauthorizedError) as wrong_aud:
        decode_access_token(issued.access_token, other_aud_settings)
    assert wrong_aud.value.code == "INVALID_TOKEN"

    # Tampered token with unsupported role
    forged_payload = {
        "sub": str(user_id),
        "jti": str(uuid.uuid4()),
        "roles": ["PARTS_CONTROLLER"],
        "token_type": "access",
        "tgen": 0,
        "iat": int(datetime.now(UTC).timestamp()),
        "exp": int((datetime.now(UTC) + timedelta(minutes=15)).timestamp()),
        "iss": test_settings.jwt_issuer,
        "aud": test_settings.jwt_audience,
    }
    forged_token = jwt.encode(
        forged_payload,
        test_settings.jwt_secret_key,
        algorithm=test_settings.jwt_algorithm,
    )
    with pytest.raises(UnauthorizedError) as forged:
        decode_access_token(forged_token, test_settings)
    assert forged.value.code == "INVALID_TOKEN"


def test_jwt_rejects_algorithm_confusion_attacks(test_settings: Settings) -> None:
    now_i = int(datetime.now(UTC).timestamp())
    base_payload = {
        "sub": str(uuid.uuid4()),
        "jti": str(uuid.uuid4()),
        "roles": ["MANAGER"],
        "token_type": "access",
        "tgen": 0,
        "iat": now_i,
        "exp": now_i + 600,
        "iss": test_settings.jwt_issuer,
        "aud": test_settings.jwt_audience,
    }

    # alg=none token
    none_token = jwt.encode(base_payload, "", algorithm="none")
    with pytest.raises(UnauthorizedError) as none_exc:
        decode_access_token(none_token, test_settings)
    assert none_exc.value.code == "INVALID_TOKEN"

    # HS384 token presented when server pins HS256
    hs384_token = jwt.encode(base_payload, test_settings.jwt_secret_key, algorithm="HS384")
    with pytest.raises(UnauthorizedError) as hs384_exc:
        decode_access_token(hs384_token, test_settings)
    assert hs384_exc.value.code == "INVALID_TOKEN"

    # Forged RS256 header token
    header_b64 = (
        base64.urlsafe_b64encode(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
        .rstrip(b"=")
        .decode()
    )
    payload_b64 = base64.urlsafe_b64encode(json.dumps(base_payload).encode()).rstrip(b"=").decode()
    rs256_fake = f"{header_b64}.{payload_b64}.ZmFrZXNpZw"
    with pytest.raises(UnauthorizedError) as rs256_exc:
        decode_access_token(rs256_fake, test_settings)
    assert rs256_exc.value.code == "INVALID_TOKEN"


@pytest.mark.parametrize(
    "claim_override",
    [
        {"roles": []},
        {"token_type": "refresh"},
        {"iat": True},
        {"tgen": True},
        {"tgen": -1},
        {"sub": "not-a-uuid"},
        {"jti": "   "},
        {"jti": "not-a-uuid"},
        {"aud": ["silverline-serviceflow-staff", "other-aud"]},
    ],
)
def test_jwt_rejects_invalid_claim_types_and_empty_roles(
    test_settings: Settings,
    claim_override: dict[str, object],
) -> None:
    now_i = int(datetime.now(UTC).timestamp())
    payload: dict[str, object] = {
        "sub": str(uuid.uuid4()),
        "jti": str(uuid.uuid4()),
        "roles": ["TECHNICIAN"],
        "token_type": "access",
        "tgen": 0,
        "iat": now_i,
        "exp": now_i + 600,
        "iss": test_settings.jwt_issuer,
        "aud": test_settings.jwt_audience,
    }
    payload.update(claim_override)
    token = jwt.encode(
        payload,
        test_settings.jwt_secret_key,
        algorithm=test_settings.jwt_algorithm,
    )
    with pytest.raises(UnauthorizedError) as exc_info:
        decode_access_token(token, test_settings)
    assert exc_info.value.code == "INVALID_TOKEN"


def test_jwt_rejects_future_iat_and_missing_required_claims(test_settings: Settings) -> None:
    now_i = int(datetime.now(UTC).timestamp())
    future_payload = {
        "sub": str(uuid.uuid4()),
        "jti": str(uuid.uuid4()),
        "roles": ["TECHNICIAN"],
        "token_type": "access",
        "tgen": 0,
        "iat": now_i + 3600,
        "exp": now_i + 7200,
        "iss": test_settings.jwt_issuer,
        "aud": test_settings.jwt_audience,
    }
    future_tok = jwt.encode(
        future_payload,
        test_settings.jwt_secret_key,
        algorithm=test_settings.jwt_algorithm,
    )
    with pytest.raises(UnauthorizedError) as exc_info:
        decode_access_token(future_tok, test_settings)
    assert exc_info.value.code == "INVALID_TOKEN"

    for required_claim in ("sub", "jti", "iat", "exp", "iss", "aud", "token_type", "tgen"):
        partial = {
            "sub": str(uuid.uuid4()),
            "jti": str(uuid.uuid4()),
            "roles": ["TECHNICIAN"],
            "token_type": "access",
            "tgen": 0,
            "iat": now_i,
            "exp": now_i + 600,
            "iss": test_settings.jwt_issuer,
            "aud": test_settings.jwt_audience,
        }
        del partial[required_claim]
        missing_tok = jwt.encode(
            partial,
            test_settings.jwt_secret_key,
            algorithm=test_settings.jwt_algorithm,
        )
        with pytest.raises(UnauthorizedError) as missing_exc:
            decode_access_token(missing_tok, test_settings)
        assert missing_exc.value.code == "INVALID_TOKEN"


def test_create_access_token_rejects_empty_roles_or_negative_generation(
    test_settings: Settings,
) -> None:
    with pytest.raises(ValueError, match="at least one approved role"):
        create_access_token(user_id=uuid.uuid4(), roles=[], settings=test_settings)
    with pytest.raises(ValueError, match="non-negative"):
        create_access_token(
            user_id=uuid.uuid4(),
            roles=[StaffRole.TECHNICIAN],
            settings=test_settings,
            token_generation=-1,
        )


# ---------------------------------------------------------------------------
# KAN-206 & KAN-211: Staff login endpoint & safe authentication errors
# ---------------------------------------------------------------------------
def test_staff_login_succeeds_with_username_and_email_case_insensitively(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    manager = seeded_staff_users["manager"]
    assert manager.last_login_at is None

    by_username = client.post(
        "/api/v1/auth/login",
        json={"username": "  MANAGER.USER ", "password": TEST_STAFF_PASSWORD},
    )
    assert by_username.status_code == 200
    body = by_username.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 1800
    assert body["access_token"]
    assert body["user"]["user_id"] == str(manager.user_id)
    assert body["user"]["username"] == "manager.user"
    assert body["user"]["roles"] == ["MANAGER"]
    assert body["user"]["last_login_at"] is not None
    assert "password_hash" not in body["user"]
    assert TEST_STAFF_PASSWORD not in by_username.text

    refreshed = staff_user_repo.get_by_id(manager.user_id)
    assert refreshed is not None
    assert refreshed.last_login_at is not None

    by_email = client.post(
        "/api/v1/auth/login",
        json={"username": "MANAGER@SILVERLINE.EXAMPLE.COM", "password": TEST_STAFF_PASSWORD},
    )
    assert by_email.status_code == 200
    assert by_email.json()["user"]["user_id"] == str(manager.user_id)


@pytest.mark.parametrize(
    ("username", "password"),
    [
        ("nonexistent.staff", TEST_STAFF_PASSWORD),
        ("manager.user", "WrongPassword#999"),
        ("inactive.user", TEST_STAFF_PASSWORD),
    ],
)
def test_staff_login_returns_uniform_safe_error_for_invalid_or_inactive_accounts(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    username: str,
    password: str,
) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Invalid username or password.",
        "code": "INVALID_CREDENTIALS",
    }
    assert response.headers.get("www-authenticate") == "Bearer"
    assert password not in response.text
    assert TEST_JWT_SECRET not in response.text


def test_login_validation_error_never_echoes_password(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "   ", "password": "VerySecretPassword!123"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert "VerySecretPassword!123" not in response.text


def test_no_customer_login_or_public_registration_routes_exist(client: TestClient) -> None:
    openapi_paths = set(client.get("/openapi.json").json()["paths"].keys())
    forbidden_substrings = ("register", "signup", "customer-login", "customers/login")
    for path in openapi_paths:
        lowered = path.lower()
        assert all(term not in lowered for term in forbidden_substrings)

    for probe_path in ("/api/v1/auth/register", "/api/v1/auth/signup", "/api/v1/customer/login"):
        resp = client.post(probe_path, json={})
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# KAN-209: Current-user retrieval
# ---------------------------------------------------------------------------
def test_auth_me_returns_current_active_staff_user(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "tech.user", "password": TEST_STAFF_PASSWORD},
    )
    token = login_resp.json()["access_token"]

    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    payload = me_resp.json()
    assert payload["username"] == "tech.user"
    assert payload["roles"] == ["TECHNICIAN"]
    assert payload["is_active"] is True
    assert "password_hash" not in payload


@pytest.mark.parametrize(
    ("headers", "expected_code"),
    [
        ({}, "AUTHENTICATION_REQUIRED"),
        ({"Authorization": "Basic dXNlcjpwYXNz"}, "AUTHENTICATION_REQUIRED"),
        ({"Authorization": "Bearer not-a-jwt"}, "INVALID_TOKEN"),
    ],
)
def test_auth_me_rejects_missing_or_malformed_bearer_tokens(
    client: TestClient,
    headers: dict[str, str],
    expected_code: str,
) -> None:
    response = client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.json()["code"] == expected_code
    assert response.headers.get("www-authenticate") == "Bearer"


def test_auth_me_rejects_expired_token(
    client: TestClient,
    test_settings: Settings,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    expired = create_access_token(
        user_id=seeded_staff_users["front_desk"].user_id,
        roles=[StaffRole.FRONT_DESK],
        settings=test_settings,
        expires_delta=timedelta(minutes=5),
        now=datetime.now(UTC) - timedelta(hours=1),
    )

    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {expired.access_token}"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "TOKEN_EXPIRED"


def test_auth_me_rejects_user_deactivated_after_login(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    tech = seeded_staff_users["technician"]
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"username": tech.username, "password": TEST_STAFF_PASSWORD},
    )
    token = login_resp.json()["access_token"]

    staff_user_repo.set_active_status(tech.user_id, False)

    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 401
    assert me_resp.json()["code"] == "ACCOUNT_INACTIVE"


# ---------------------------------------------------------------------------
# KAN-210: Logout / session invalidation
# ---------------------------------------------------------------------------
def test_logout_revokes_token_without_affecting_other_sessions(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager_token = client.post(
        "/api/v1/auth/login",
        json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
    ).json()["access_token"]
    tech_token = client.post(
        "/api/v1/auth/login",
        json={"username": "tech.user", "password": TEST_STAFF_PASSWORD},
    ).json()["access_token"]

    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json() == {"detail": "Successfully logged out.", "revoked": True}

    # Revoked token can no longer access /me or /logout.
    me_after = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert me_after.status_code == 401
    assert me_after.json()["code"] == "TOKEN_REVOKED"

    second_logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {manager_token}"},
    )
    assert second_logout.status_code == 401
    assert second_logout.json()["code"] == "TOKEN_REVOKED"

    # Other active user's session remains valid.
    tech_me = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {tech_token}"},
    )
    assert tech_me.status_code == 200


def test_user_level_revocation_invalidates_prior_tokens(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    token_revocation_store: InMemoryTokenRevocationStore,
) -> None:
    desk = seeded_staff_users["front_desk"]
    token = client.post(
        "/api/v1/auth/login",
        json={"username": desk.username, "password": TEST_STAFF_PASSWORD},
    ).json()["access_token"]

    token_revocation_store.revoke_user_tokens(
        desk.user_id,
        revoked_at=datetime.now(UTC) + timedelta(seconds=1),
    )

    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401
    assert resp.json()["code"] == "TOKEN_REVOKED"


# ---------------------------------------------------------------------------
# Security logging & fail-closed default repository
# ---------------------------------------------------------------------------
def test_auth_logs_never_leak_passwords_tokens_or_secrets(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    client.post(
        "/api/v1/auth/login",
        json={"username": "manager.user", "password": "BadPassword#LeakCheck"},
    )
    ok_resp = client.post(
        "/api/v1/auth/login",
        json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
    )
    token = ok_resp.json()["access_token"]
    client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})

    combined_logs = "\n".join(record.getMessage() for record in caplog.records)
    assert "BadPassword#LeakCheck" not in combined_logs
    assert TEST_STAFF_PASSWORD not in combined_logs
    assert TEST_JWT_SECRET not in combined_logs
    assert token not in combined_logs


def test_default_unconfigured_repositories_and_durable_revocation_fail_closed_safely(
    test_settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)
    app = create_application(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: UnconfiguredStaffUserRepository()
    app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: InMemoryFailedLoginTracker()
    with TestClient(app) as raw_client:
        login_resp = raw_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
    assert login_resp.status_code == 503
    assert login_resp.json() == {
        "detail": "Authentication service is temporarily unavailable.",
        "code": "AUTH_SERVICE_UNAVAILABLE",
    }
    assert "M1-05" not in login_resp.text
    assert "app_user" not in login_resp.text
    assert TEST_STAFF_PASSWORD not in login_resp.text
    assert any("M1-05" in r.getMessage() for r in caplog.records)

    # M-7: UnconfiguredRoleRepository fails closed safely without leaking internals.
    role_repo = UnconfiguredRoleRepository()
    with pytest.raises(ServiceUnavailableError) as role_exc:
        role_repo.list_roles()
    assert role_exc.value.status_code == 503
    assert role_exc.value.code == "AUTH_SERVICE_UNAVAILABLE"
    assert "M1-05" not in role_exc.value.message

    # H-1: UnconfiguredTokenRevocationStore fails closed safely when database store not bound.
    durable_store = UnconfiguredTokenRevocationStore("database")
    with pytest.raises(ServiceUnavailableError) as rev_exc:
        durable_store.is_token_revoked("jti-1")
    assert rev_exc.value.status_code == 503
    assert rev_exc.value.code == "AUTH_SERVICE_UNAVAILABLE"
    assert "database" not in rev_exc.value.message.lower()


def test_auth_endpoints_emit_no_store_cache_headers_on_success_and_all_errors(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
    token_revocation_store: InMemoryTokenRevocationStore,
) -> None:
    tight_limiter = InMemoryLoginRateLimiter(max_attempts=2, max_ip_attempts=10, window_seconds=60)
    app = create_application(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: tight_limiter
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: InMemoryFailedLoginTracker()

    @app.get("/api/v1/auth/probe-403")
    def probe_403() -> None:
        raise ForbiddenError("Forbidden auth test probe.")

    with TestClient(app) as auth_client:
        # 200 login / me / logout
        login_ok = auth_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
        assert login_ok.status_code == 200
        assert login_ok.headers.get("cache-control") == "no-store"
        assert login_ok.headers.get("pragma") == "no-cache"

        token = login_ok.json()["access_token"]
        me_ok = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me_ok.status_code == 200
        assert me_ok.headers.get("cache-control") == "no-store"
        assert me_ok.headers.get("pragma") == "no-cache"

        logout_ok = auth_client.post(
            "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"}
        )
        assert logout_ok.status_code == 200
        assert logout_ok.headers.get("cache-control") == "no-store"
        assert logout_ok.headers.get("pragma") == "no-cache"

        # 401 unauthenticated / invalid creds
        resp_401 = auth_client.get("/api/v1/auth/me")
        assert resp_401.status_code == 401
        assert resp_401.headers.get("cache-control") == "no-store"
        assert resp_401.headers.get("pragma") == "no-cache"

        # 403 forbidden under /api/v1/auth/*
        resp_403 = auth_client.get("/api/v1/auth/probe-403")
        assert resp_403.status_code == 403
        assert resp_403.headers.get("cache-control") == "no-store"
        assert resp_403.headers.get("pragma") == "no-cache"

        # 422 validation error
        resp_422 = auth_client.post("/api/v1/auth/login", json={"username": "", "password": ""})
        assert resp_422.status_code == 422
        assert resp_422.headers.get("cache-control") == "no-store"
        assert resp_422.headers.get("pragma") == "no-cache"

        # 429 rate-limited (manager.user already used 1 attempt above; 2nd is 401, 3rd is 429)
        auth_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": "WrongPassword#1"},
        )
        resp_429 = auth_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": "WrongPassword#2"},
        )
        assert resp_429.status_code == 429
        assert resp_429.headers.get("cache-control") == "no-store"
        assert resp_429.headers.get("pragma") == "no-cache"

    # 503 unconfigured repository on /api/v1/auth/login
    raw_app = create_application(settings=test_settings)
    raw_app.dependency_overrides[get_settings] = lambda: test_settings
    raw_app.dependency_overrides[get_staff_user_repository] = lambda: (
        UnconfiguredStaffUserRepository()
    )
    raw_app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    raw_app.dependency_overrides[get_failed_login_tracker_dep] = lambda: (
        InMemoryFailedLoginTracker()
    )
    with TestClient(raw_app) as raw_client:
        resp_503 = raw_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
        assert resp_503.status_code == 503
        assert resp_503.headers.get("cache-control") == "no-store"
        assert resp_503.headers.get("pragma") == "no-cache"


def test_same_second_deactivate_reactivate_relogin_works_while_old_token_stays_revoked(
    client: TestClient,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    manager_token = client.post(
        "/api/v1/auth/login",
        json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
    ).json()["access_token"]
    manager_headers = {"Authorization": f"Bearer {manager_token}"}

    tech = seeded_staff_users["technician"]
    old_token = client.post(
        "/api/v1/auth/login",
        json={"username": tech.username, "password": TEST_STAFF_PASSWORD},
    ).json()["access_token"]

    # Rapid same-second deactivate -> reactivate -> relogin.
    assert (
        client.patch(
            f"/api/v1/users/{tech.user_id}/status",
            headers=manager_headers,
            json={"is_active": False},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/users/{tech.user_id}/status",
            headers=manager_headers,
            json={"is_active": True},
        ).status_code
        == 200
    )

    relogin_resp = client.post(
        "/api/v1/auth/login",
        json={"username": tech.username, "password": TEST_STAFF_PASSWORD},
    )
    assert relogin_resp.status_code == 200
    new_token = relogin_resp.json()["access_token"]

    # New post-reactivation token works immediately even within the same wall-clock second.
    new_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"})
    assert new_me.status_code == 200

    # Old pre-deactivation token remains permanently revoked.
    old_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert old_me.status_code == 401
    assert old_me.json()["code"] == "TOKEN_REVOKED"


def test_active_user_without_roles_and_deleted_user_are_rejected_on_me(
    client: TestClient,
    test_settings: Settings,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    tech = seeded_staff_users["technician"]
    token = client.post(
        "/api/v1/auth/login",
        json={"username": tech.username, "password": TEST_STAFF_PASSWORD},
    ).json()["access_token"]

    # Strip roles directly in repo while keeping user active (M-2).
    staff_user_repo.set_roles(tech.user_id, [])
    no_roles_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert no_roles_resp.status_code == 401
    assert no_roles_resp.json()["code"] == "NO_ASSIGNED_ROLES"

    # Token for a nonexistent/deleted user UUID is rejected on /me and /logout.
    ghost_token = create_access_token(
        user_id=uuid.uuid4(),
        roles=[StaffRole.TECHNICIAN],
        settings=test_settings,
    ).access_token
    ghost_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {ghost_token}"})
    assert ghost_me.status_code == 401
    assert ghost_me.json()["code"] == "INVALID_TOKEN"

    ghost_logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {ghost_token}"},
    )
    assert ghost_logout.status_code == 401
    assert ghost_logout.json()["code"] == "INVALID_TOKEN"


def test_authenticate_fails_closed_when_update_last_login_returns_none(
    test_settings: Settings,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(staff_user_repo, "update_last_login", lambda _uid, _dt: None)
    service = AuthService(
        user_repo=staff_user_repo,
        revocation_store=token_revocation_store,
        settings=test_settings,
    )
    with pytest.raises(UnauthorizedError) as exc_info:
        service.authenticate(identifier="manager.user", password=TEST_STAFF_PASSWORD)
    assert exc_info.value.code == "INVALID_CREDENTIALS"


def test_argon2_concurrency_limiter_fails_fast_when_saturated() -> None:
    limiter = Argon2ConcurrencyLimiter(max_concurrency=1, acquire_timeout_seconds=0.05)
    entered = threading.Event()
    release = threading.Event()

    def hold_slot() -> None:
        with limiter.acquire():
            entered.set()
            release.wait(timeout=2.0)

    worker = threading.Thread(target=hold_slot)
    worker.start()
    try:
        assert entered.wait(timeout=1.0)
        with pytest.raises(ServiceUnavailableError) as exc_info:
            hash_password("BlockedByConcurrency#1", limiter=limiter)
        assert exc_info.value.status_code == 503
        assert exc_info.value.code == "AUTH_BUSY"
        assert exc_info.value.headers is not None
        assert "Retry-After" in exc_info.value.headers
    finally:
        release.set()
        worker.join(timeout=2.0)


def test_login_rate_limiter_enforces_429_before_running_argon2(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
    token_revocation_store: InMemoryTokenRevocationStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tight_limiter = InMemoryLoginRateLimiter(max_attempts=2, max_ip_attempts=10, window_seconds=60)
    app = create_application(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: tight_limiter
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: InMemoryFailedLoginTracker()

    verify_calls = 0
    real_verify = auth_service_module.verify_password

    def counting_verify(plain: str, stored_hash: str) -> bool:
        nonlocal verify_calls
        verify_calls += 1
        return real_verify(plain, stored_hash)

    monkeypatch.setattr(auth_service_module, "verify_password", counting_verify)

    with TestClient(app) as limited_client:
        first = limited_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": "WrongPassword#1"},
        )
        second = limited_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": "WrongPassword#2"},
        )
        assert verify_calls == 2
        third = limited_client.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )

    assert first.status_code == 401
    assert second.status_code == 401
    assert third.status_code == 429
    assert third.json()["code"] == "RATE_LIMIT_EXCEEDED"
    assert third.headers.get("retry-after") is not None
    # Argon2id must NOT execute on the rate-limited request.
    assert verify_calls == 2


def test_in_memory_revocation_store_never_resets_generations_and_fails_closed_at_capacity(
    test_settings: Settings,
) -> None:
    # Exact N-1 regression: second deactivation must advance 1 -> 2 and revoke tgen=1 tokens.
    store = InMemoryTokenRevocationStore(max_entries=2)
    uid = uuid.uuid4()
    gen1 = store.revoke_user_tokens(uid)
    assert gen1 == 1

    tok_gen1 = create_access_token(
        user_id=uid,
        roles=[StaffRole.TECHNICIAN],
        settings=test_settings,
        token_generation=gen1,
    )
    claims_gen1 = decode_access_token(tok_gen1.access_token, test_settings)
    assert (
        store.is_user_token_revoked(
            uid,
            claims_gen1.iat,
            token_generation=claims_gen1.token_generation,
        )
        is False
    )

    gen2 = store.revoke_user_tokens(uid)
    assert gen2 == 2
    assert (
        store.is_user_token_revoked(
            uid,
            claims_gen1.iat,
            token_generation=claims_gen1.token_generation,
        )
        is True
    )

    # Capacity exhaustion for user generations fails closed without evicting active users.
    uid2 = uuid.uuid4()
    uid3 = uuid.uuid4()
    assert store.revoke_user_tokens(uid2) == 1
    with pytest.raises(ServiceUnavailableError) as cap_exc:
        store.revoke_user_tokens(uid3)
    assert cap_exc.value.status_code == 503
    assert cap_exc.value.code == "REVOCATION_STORE_CAPACITY_EXCEEDED"
    # Existing user generations remain intact and are NEVER reset/evicted.
    assert store.get_user_token_generation(uid) == 2
    assert store.get_user_token_generation(uid2) == 1
    assert (
        store.is_user_token_revoked(
            uid,
            claims_gen1.iat,
            token_generation=claims_gen1.token_generation,
        )
        is True
    )

    # JTI capacity exhaustion fails closed without evicting unexpired revoked JTIs.
    now = datetime.now(UTC)
    store.revoke_token("expired-jti", now - timedelta(seconds=10))
    assert store.is_token_revoked("expired-jti") is False

    store.revoke_token("jti-1", now + timedelta(seconds=30))
    store.revoke_token("jti-2", now + timedelta(seconds=60))
    with pytest.raises(ServiceUnavailableError) as jti_cap_exc:
        store.revoke_token("jti-3", now + timedelta(seconds=90))
    assert jti_cap_exc.value.status_code == 503
    assert jti_cap_exc.value.code == "REVOCATION_STORE_CAPACITY_EXCEEDED"
    assert store.is_token_revoked("jti-1") is True
    assert store.is_token_revoked("jti-2") is True


def test_n3_rate_limiter_isolates_client_ips_collapses_aliases_and_blocks_spraying(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
    token_revocation_store: InMemoryTokenRevocationStore,
) -> None:
    # Configure trusted proxy so tests can simulate distinct client IPs cleanly.
    proxy_settings = test_settings.model_copy(
        update={"trusted_proxy_ips": ["127.0.0.1/32"]},
    )
    limiter = InMemoryLoginRateLimiter(max_attempts=2, max_ip_attempts=3, window_seconds=60)
    app = create_application(settings=proxy_settings)
    app.dependency_overrides[get_settings] = lambda: proxy_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: limiter
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: InMemoryFailedLoginTracker(
        max_attempts=50,
    )

    with TestClient(app, client=("127.0.0.1", 50000)) as proxy_client:
        # 1. Attacker IP 203.0.113.10 alternates username + email alias of manager.user.
        r1 = proxy_client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": "203.0.113.10"},
            json={"username": "manager.user", "password": "WrongPassword#1"},
        )
        r2 = proxy_client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": "203.0.113.10"},
            json={"username": "MANAGER@SILVERLINE.EXAMPLE.COM", "password": "WrongPassword#2"},
        )
        # 3rd attempt via either alias is throttled (no alias doubling!).
        r3 = proxy_client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": "203.0.113.10"},
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429

        # 2. Legitimate manager from different IP 198.51.100.5 is NOT locked out!
        legit = proxy_client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": "198.51.100.5"},
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
        assert legit.status_code == 200

        # 3. One attacker IP 203.0.113.99 spraying multiple accounts hits max_ip_attempts=3.
        for idx in range(3):
            spray = proxy_client.post(
                "/api/v1/auth/login",
                headers={"X-Forwarded-For": "203.0.113.99"},
                json={"username": f"nonexistent.{idx}", "password": "WrongPassword#1"},
            )
            assert spray.status_code == 401
        spray_blocked = proxy_client.post(
            "/api/v1/auth/login",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={"username": "tech.user", "password": TEST_STAFF_PASSWORD},
        )
        assert spray_blocked.status_code == 429


def test_n3_trusted_and_untrusted_forwarded_headers() -> None:
    # Untrusted / empty proxy config completely ignores X-Forwarded-For.
    assert (
        resolve_client_ip(
            peer_host="203.0.113.5",
            x_forwarded_for="198.51.100.1",
            trusted_proxy_cidrs=[],
        )
        == "203.0.113.5"
    )
    assert (
        resolve_client_ip(
            peer_host="203.0.113.5",
            x_forwarded_for="198.51.100.1",
            trusted_proxy_cidrs=["10.0.0.0/8"],
        )
        == "203.0.113.5"
    )

    # Trusted proxy walks right-to-left, defeating client-spoofed left-hand entries.
    assert (
        resolve_client_ip(
            peer_host="10.0.0.5",
            x_forwarded_for="1.2.3.4, 198.51.100.9, 10.0.0.2",
            trusted_proxy_cidrs=["10.0.0.0/8"],
        )
        == "198.51.100.9"
    )

    # Malformed X-Forwarded-For falls back safely to peer_host.
    assert (
        resolve_client_ip(
            peer_host="10.0.0.5",
            x_forwarded_for="not-an-ip, 198.51.100.9",
            trusted_proxy_cidrs=["10.0.0.0/8"],
        )
        == "10.0.0.5"
    )


def test_n3_rate_limiter_sliding_window_recovery_capacity_fail_safe_and_disabled_toggle(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
    token_revocation_store: InMemoryTokenRevocationStore,
) -> None:
    # Sliding-window recovery + fail-safe capacity exhaustion (no active bucket eviction).
    now_box = [1000.0]
    limiter = InMemoryLoginRateLimiter(
        max_attempts=1,
        max_ip_attempts=5,
        window_seconds=60,
        max_buckets=2,
        clock=lambda: now_box[0],
    )
    limiter.check_and_record(client_key="198.51.100.1", account_key="uid:a")

    # Capacity of 2 buckets (ip + pair) is now full; another IP fails closed (429),
    # and the first IP's active bucket is NOT evicted.
    with pytest.raises(Exception) as cap_exc:
        limiter.check_and_record(client_key="198.51.100.2", account_key="uid:b")
    assert getattr(cap_exc.value, "status_code", None) == 429

    with pytest.raises(Exception) as still_limited:
        limiter.check_and_record(client_key="198.51.100.1", account_key="uid:a")
    assert getattr(still_limited.value, "status_code", None) == 429

    # Advance past window_seconds -> stale buckets prune and recovery succeeds.
    now_box[0] += 61.0
    limiter.check_and_record(client_key="198.51.100.1", account_key="uid:a")

    # Disabled rate limiter toggle allows repeated attempts.
    disabled_settings = test_settings.model_copy(update={"auth_login_rate_limit_enabled": False})
    tight = InMemoryLoginRateLimiter(max_attempts=1, max_ip_attempts=1, window_seconds=60)
    app = create_application(settings=disabled_settings)
    app.dependency_overrides[get_settings] = lambda: disabled_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: tight
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: InMemoryFailedLoginTracker(
        max_attempts=50,
    )
    with TestClient(app) as no_limit_client:
        for _ in range(3):
            resp = no_limit_client.post(
                "/api/v1/auth/login",
                json={"username": "manager.user", "password": "WrongPassword#1"},
            )
            assert resp.status_code == 401


def test_http_fail_closed_for_unconfigured_role_repo_and_durable_revocation_and_argon2_busy(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    seeded_staff_users: dict[str, StaffUserRecord],
    token_revocation_store: InMemoryTokenRevocationStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. UnconfiguredRoleRepository fails closed via HTTP GET /api/v1/users/roles.
    app_default_roles = create_application(settings=test_settings)
    app_default_roles.dependency_overrides[get_settings] = lambda: test_settings
    app_default_roles.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app_default_roles.dependency_overrides[get_audit_log_repository] = lambda: (
        InMemoryAuditLogRepository()
    )
    app_default_roles.dependency_overrides[get_failed_login_tracker_dep] = lambda: (
        InMemoryFailedLoginTracker()
    )
    app_default_roles.dependency_overrides[get_role_repository] = lambda: (
        UnconfiguredRoleRepository()
    )
    app_default_roles.dependency_overrides[get_token_revocation_store_dep] = lambda: (
        token_revocation_store
    )
    with TestClient(app_default_roles) as c_roles:
        token = c_roles.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        ).json()["access_token"]
        roles_resp = c_roles.get(
            "/api/v1/users/roles",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert roles_resp.status_code == 503
    assert roles_resp.json() == {
        "detail": "Authentication service is temporarily unavailable.",
        "code": "AUTH_SERVICE_UNAVAILABLE",
    }
    assert "M1-05" not in roles_resp.text

    # 2. Unconfigured durable revocation store (database) fails closed via HTTP /login and /me.
    db_revocation_settings = test_settings.model_copy(
        update={"token_revocation_backend": "database"}
    )
    app_db_rev = create_application(settings=db_revocation_settings)
    app_db_rev.dependency_overrides[get_settings] = lambda: db_revocation_settings
    app_db_rev.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app_db_rev.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app_db_rev.dependency_overrides[get_failed_login_tracker_dep] = lambda: (
        InMemoryFailedLoginTracker()
    )
    # Intentionally do NOT override get_token_revocation_store_dep!
    signed_tok = create_access_token(
        user_id=seeded_staff_users["manager"].user_id,
        roles=[StaffRole.MANAGER],
        settings=db_revocation_settings,
    ).access_token
    with TestClient(app_db_rev) as c_db_rev:
        login_503 = c_db_rev.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
        me_503 = c_db_rev.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {signed_tok}"},
        )
    for resp in (login_503, me_503):
        assert resp.status_code == 503
        assert resp.json()["code"] == "AUTH_SERVICE_UNAVAILABLE"
        assert "database" not in resp.text.lower()
        assert resp.headers.get("cache-control") == "no-store"

    # 3. HTTP 503 AUTH_BUSY + Retry-After when Argon2 concurrency limiter is saturated.
    busy_settings = test_settings.model_copy(
        update={"auth_argon2_max_concurrency": 1, "auth_argon2_acquire_timeout_seconds": 0.05}
    )
    app_busy = create_application(settings=busy_settings)
    app_busy.dependency_overrides[get_settings] = lambda: busy_settings
    app_busy.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app_busy.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app_busy.dependency_overrides[get_failed_login_tracker_dep] = lambda: (
        InMemoryFailedLoginTracker()
    )
    app_busy.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app_busy.dependency_overrides[get_role_repository] = lambda: UnconfiguredRoleRepository()

    from app.core.security import get_argon2_limiter

    limiter = get_argon2_limiter()
    entered = threading.Event()
    release = threading.Event()

    def hold_slot() -> None:
        with limiter.acquire():
            entered.set()
            release.wait(timeout=2.0)

    t = threading.Thread(target=hold_slot)
    t.start()
    try:
        assert entered.wait(timeout=1.0)
        with TestClient(app_busy) as c_busy:
            busy_resp = c_busy.post(
                "/api/v1/auth/login",
                json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
            )
        assert busy_resp.status_code == 503
        assert busy_resp.json()["code"] == "AUTH_BUSY"
        assert busy_resp.headers.get("retry-after") is not None
        assert busy_resp.headers.get("cache-control") == "no-store"
        assert busy_resp.headers.get("pragma") == "no-cache"
    finally:
        release.set()
        t.join(timeout=2.0)


def test_logout_rejects_missing_expired_malformed_and_deactivated_user_tokens(
    client: TestClient,
    test_settings: Settings,
    seeded_staff_users: dict[str, StaffUserRecord],
    staff_user_repo: InMemoryStaffUserRepository,
) -> None:
    # Missing Authorization header
    missing = client.post("/api/v1/auth/logout")
    assert missing.status_code == 401
    assert missing.json()["code"] == "AUTHENTICATION_REQUIRED"

    # Expired token
    expired = create_access_token(
        user_id=seeded_staff_users["manager"].user_id,
        roles=[StaffRole.MANAGER],
        settings=test_settings,
        expires_delta=timedelta(minutes=5),
        now=datetime.now(UTC) - timedelta(hours=1),
    ).access_token
    exp_resp = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {expired}"})
    assert exp_resp.status_code == 401
    assert exp_resp.json()["code"] == "TOKEN_EXPIRED"

    # Malformed multi-segment Bearer header
    valid_tok = client.post(
        "/api/v1/auth/login",
        json={"username": "tech.user", "password": TEST_STAFF_PASSWORD},
    ).json()["access_token"]
    malformed = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {valid_tok} extra-segment"},
    )
    assert malformed.status_code == 401
    assert malformed.json()["code"] == "INVALID_TOKEN"

    # Deactivated user attempting logout
    tech = seeded_staff_users["technician"]
    staff_user_repo.set_active_status(tech.user_id, False)
    deact_logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {valid_tok}"},
    )
    assert deact_logout.status_code == 401
    assert deact_logout.json()["code"] == "ACCOUNT_INACTIVE"


def test_account_failed_login_tracker_locks_skips_argon2_recovers_and_resets(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
    seeded_staff_users: dict[str, StaffUserRecord],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Consecutive failed logins trigger account lockout without invoking Argon2 while locked."""
    fake_now = [1000.0]
    tracker = InMemoryFailedLoginTracker(
        max_attempts=3,
        window_seconds=600,
        lockout_seconds=120,
        clock=lambda: fake_now[0],
    )
    audit_repo = InMemoryAuditLogRepository()

    app = create_application(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_role_repository] = lambda: role_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: audit_repo
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: InMemoryLoginRateLimiter(
        max_attempts=50,
        max_ip_attempts=100,
        window_seconds=60,
    )
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: tracker

    with TestClient(app) as c:
        for _ in range(3):
            r = c.post(
                "/api/v1/auth/login",
                json={"username": "manager.user", "password": "WrongPassword!999"},
            )
            assert r.status_code == 401

        # While locked, verify Argon2 is NOT invoked and HTTP 429 + Retry-After is returned.
        def fail_if_argon2_called(*args: object, **kwargs: object) -> bool:
            raise AssertionError("Argon2 must not execute while account is locked")

        monkeypatch.setattr("app.services.auth.verify_password", fail_if_argon2_called)
        locked = c.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
        assert locked.status_code == 429
        assert locked.json()["code"] == "ACCOUNT_TEMPORARILY_LOCKED"
        assert locked.headers.get("retry-after") is not None
        assert locked.headers.get("cache-control") == "no-store"

        # Advance clock past cooldown, restore verify_password, and verify login succeeds & resets.
        monkeypatch.undo()
        fake_now[0] += 121.0
        ok = c.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
        assert ok.status_code == 200

        # After successful login reset, a single failed attempt must NOT immediately re-lock.
        one_fail = c.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": "WrongPassword!999"},
        )
        assert one_fail.status_code == 401


def test_unconfigured_database_failed_login_tracker_fails_closed_via_http(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    db_tracker_settings = test_settings.model_copy(update={"failed_login_backend": "database"})
    app = create_application(settings=db_tracker_settings)
    app.dependency_overrides[get_settings] = lambda: db_tracker_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_role_repository] = lambda: role_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: InMemoryAuditLogRepository()
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: InMemoryLoginRateLimiter(
        max_attempts=50,
        max_ip_attempts=100,
    )
    # Intentionally do NOT override get_failed_login_tracker_dep.
    with TestClient(app) as c:
        resp = c.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
        )
    assert resp.status_code == 503
    assert resp.json()["code"] == "AUTH_SERVICE_UNAVAILABLE"
    assert "database" not in resp.text.lower()
    assert "lockout" not in resp.text.lower()
    assert resp.headers.get("cache-control") == "no-store"


def test_auth_audit_logs_capture_trusted_proxy_ip_and_redact_all_secrets(
    test_settings: Settings,
    staff_user_repo: InMemoryStaffUserRepository,
    role_repo: InMemoryRoleRepository,
    token_revocation_store: InMemoryTokenRevocationStore,
    seeded_staff_users: dict[str, StaffUserRecord],
) -> None:
    proxy_settings = test_settings.model_copy(update={"trusted_proxy_ips": ["127.0.0.1/32"]})
    audit_repo = InMemoryAuditLogRepository()
    app = create_application(settings=proxy_settings)
    app.dependency_overrides[get_settings] = lambda: proxy_settings
    app.dependency_overrides[get_staff_user_repository] = lambda: staff_user_repo
    app.dependency_overrides[get_role_repository] = lambda: role_repo
    app.dependency_overrides[get_audit_log_repository] = lambda: audit_repo
    app.dependency_overrides[get_token_revocation_store_dep] = lambda: token_revocation_store
    app.dependency_overrides[get_login_rate_limiter_dep] = lambda: InMemoryLoginRateLimiter(
        max_attempts=50,
        max_ip_attempts=100,
    )
    app.dependency_overrides[get_failed_login_tracker_dep] = lambda: InMemoryFailedLoginTracker(
        max_attempts=10
    )

    bad_pw = "BadAuditSecret#987"
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        c.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": bad_pw},
            headers={"X-Forwarded-For": "198.51.100.25"},
        )
        ok = c.post(
            "/api/v1/auth/login",
            json={"username": "manager.user", "password": TEST_STAFF_PASSWORD},
            headers={"X-Forwarded-For": "198.51.100.25"},
        )
        assert ok.status_code == 200
        tok = ok.json()["access_token"]
        c.post(
            "/api/v1/auth/logout",
            headers={
                "Authorization": f"Bearer {tok}",
                "X-Forwarded-For": "198.51.100.25",
            },
        )

    entries = audit_repo.list_entries(limit=20)
    assert {e.action_type for e in entries} == {"LOGIN_FAILED", "LOGIN_SUCCESS", "LOGOUT"}
    assert all(e.ip_address == "198.51.100.25" for e in entries)
    raw = repr(entries)
    assert bad_pw not in raw
    assert TEST_STAFF_PASSWORD not in raw
    assert tok not in raw
    assert "$argon2id$" not in raw
