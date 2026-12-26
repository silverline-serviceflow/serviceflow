"""Unit tests for hardened environment configuration and validation."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

_PROD_JWT_SECRET = "ProdStrongSecretKey_8c4a2f1e9b7d6053_Silverline2026!"
_PROD_REDIS_URL = "rediss://:RedisStrongAuth!@redis.internal:6379/0"


def _make_settings(**overrides: object) -> Settings:
    app_env = str(overrides.get("app_env", "test")).strip().lower()
    defaults: dict[str, object] = {
        "_env_file": None,
        "app_name": "Silverline ServiceFlow API (Test)",
        "app_env": "test",
        "debug": False,
        "database_url": "postgresql+psycopg://test_user:test_pass@localhost:5432/test_db",
        "cors_origins": ["http://localhost:3000"],
        "jwt_secret_key": _PROD_JWT_SECRET,
    }
    if app_env in {"staging", "production"}:
        defaults["database_url"] = (
            "postgresql+psycopg://app_user:Str0ngDeployedDbPass!@db.internal:5432/silverline"
        )
        defaults["cors_origins"] = ["https://app.silverline.lk"]
        defaults["token_revocation_backend"] = "redis"
        defaults["token_revocation_redis_url"] = _PROD_REDIS_URL
    defaults.update(overrides)
    return Settings(**defaults)


def test_default_database_url_matches_schema_baseline() -> None:
    settings = Settings(_env_file=None)
    assert (
        settings.database_url
        == "postgresql+psycopg://serviceflow_app:change_me@localhost:5432/silverline_serviceflow"
    )
    assert settings.db_echo is False
    assert settings.db_pool_size == 5
    assert settings.db_max_overflow == 10
    assert settings.db_pool_timeout == 30
    assert settings.db_pool_recycle == 1800
    assert settings.db_connect_timeout == 5


def test_default_settings_hide_database_url_in_repr() -> None:
    settings = _make_settings(
        database_url="postgresql+psycopg://silverline:super_secret_pw@localhost:5432/silverline"
    )
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert "super_secret_pw" not in repr(settings)
    assert "database_url" not in repr(settings)


def test_normalization_for_app_env_log_level_and_log_format() -> None:
    settings = _make_settings(
        app_env="  DEVELOPMENT ",
        log_level=" warning ",
        log_format=" JSON ",
    )
    assert settings.app_env == "development"
    assert settings.is_development is True
    assert settings.is_production is False
    assert settings.effective_log_level == "WARNING"
    assert settings.effective_log_format == "json"


def test_blank_log_level_and_format_fall_back_to_defaults() -> None:
    dev_settings = _make_settings(app_env="development", debug=True, log_level=" ", log_format="")
    assert dev_settings.log_level is None
    assert dev_settings.log_format is None
    assert dev_settings.effective_log_level == "DEBUG"
    assert dev_settings.effective_log_format == "text"

    staging_settings = _make_settings(app_env="staging", debug=False)
    assert staging_settings.effective_log_level == "INFO"
    assert staging_settings.effective_log_format == "json"


@pytest.mark.parametrize("invalid_env", ["local", "prod", ""])
def test_invalid_app_env_is_rejected(invalid_env: str) -> None:
    with pytest.raises(ValidationError):
        _make_settings(app_env=invalid_env)


@pytest.mark.parametrize("field_name", ["app_name", "app_version"])
def test_blank_metadata_fields_are_rejected(field_name: str) -> None:
    with pytest.raises(ValidationError):
        _make_settings(**{field_name: "   "})


@pytest.mark.parametrize("invalid_prefix", ["", "api/v1", "/", "/api/v1/", "/api v1"])
def test_invalid_api_v1_prefix_is_rejected(invalid_prefix: str) -> None:
    with pytest.raises(ValidationError):
        _make_settings(api_v1_prefix=invalid_prefix)


def test_database_url_normalizes_postgresql_scheme_to_psycopg3() -> None:
    settings = _make_settings(
        database_url="postgresql://silverline_app:secret@db.local:5432/silverline"
    )
    assert (
        settings.database_url
        == "postgresql+psycopg://silverline_app:secret@db.local:5432/silverline"
    )


def test_database_url_preserves_explicit_psycopg3_scheme() -> None:
    raw = "postgresql+psycopg://silverline_app:secret@db.local:5432/silverline?sslmode=require"
    settings = _make_settings(database_url=raw)
    assert settings.database_url == raw


@pytest.mark.parametrize(
    "invalid_url",
    [
        "sqlite:///./local.db",
        "mysql+pymysql://user:pass@localhost:3306/db",
        "postgresql+psycopg2://user:pass@localhost:5432/db",
        "postgres://user:pass@localhost:5432/db",
        "postgresql+psycopg://user:pass@localhost:5432",
        "postgresql+psycopg://user:pass@localhost:5432/",
        "postgresql+psycopg://user:pass@:5432/silverline",
        "postgresql+psycopg://user:pass@localhost:/silverline",
        "postgresql+psycopg://user:pass@localhost:abc/silverline",
        "postgresql+psycopg://user:pass@localhost:0/silverline",
        "postgresql+psycopg://user:pass@localhost:99999/silverline",
        "postgresql+psycopg://user:pass@local host:5432/silverline",
    ],
)
def test_invalid_database_urls_are_rejected(invalid_url: str) -> None:
    with pytest.raises(ValidationError):
        _make_settings(database_url=invalid_url)


def test_cors_origins_parses_json_csv_empty_and_deduplicates() -> None:
    from_json = _make_settings(
        cors_origins='["http://localhost:3000", "https://app.silverline.lk", "http://LOCALHOST:3000"]'
    )
    assert from_json.cors_origins == ["http://localhost:3000", "https://app.silverline.lk"]

    from_csv = _make_settings(
        cors_origins="http://localhost:3000, https://staging.silverline.lk:8443"
    )
    assert from_csv.cors_origins == [
        "http://localhost:3000",
        "https://staging.silverline.lk:8443",
    ]

    empty = _make_settings(cors_origins="   ")
    assert empty.cors_origins == []


@pytest.mark.parametrize(
    "invalid_origins",
    [
        '["http://localhost:3000"',  # malformed JSON
        '{"origin": "http://localhost:3000"}',  # JSON non-list
        ["*"],
        ["https://*.silverline.lk"],
        ["not-a-url"],
        ["http://"],
        ["http://[::1"],
        ["ftp://silverline.lk"],
        ["javascript:alert(1)"],
        ["http://user:pass@localhost:3000"],
        ["https://user@app.silverline.lk"],
        ["https://@app.silverline.lk"],
        ["http://localhost:abc"],
        ["http://localhost:0"],
        ["http://localhost:99999"],
        ["http://localhost:"],
        ["http://[::1]:"],
        ["http://localhost:3000/"],
        ["http://localhost:3000/api"],
        ["http://localhost:3000?foo=bar"],
        ["http://localhost:3000?"],
        ["http://localhost:3000#section"],
        ["http://localhost:3000#"],
        ["http://local host:3000"],
        ["http://localhost:3000\r\nX-Injected: 1"],
    ],
)
def test_invalid_cors_origins_are_rejected(invalid_origins: object) -> None:
    with pytest.raises(ValidationError):
        _make_settings(cors_origins=invalid_origins)


def test_production_settings_valid_configuration() -> None:
    settings = _make_settings(
        app_env="production",
        debug=False,
        database_url="postgresql://prod_user:Str0ngProdPass!@db.internal:5432/silverline_prod",
        cors_origins=["https://app.silverline.lk"],
    )
    assert settings.is_production is True
    assert settings.database_url.startswith("postgresql+psycopg://")
    assert settings.docs_enabled is False
    assert settings.effective_log_level == "INFO"
    assert settings.effective_log_format == "json"


def test_production_rejects_debug_true() -> None:
    with pytest.raises(ValidationError, match="DEBUG"):
        _make_settings(
            app_env="production",
            debug=True,
            database_url="postgresql+psycopg://prod:realpass@db.internal:5432/prod",
            cors_origins=["https://app.silverline.lk"],
        )


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("db_pool_size", 0),
        ("db_pool_size", 51),
        ("db_max_overflow", -1),
        ("db_max_overflow", 101),
        ("db_pool_timeout", 0),
        ("db_pool_timeout", 121),
        ("db_pool_recycle", 59),
        ("db_pool_recycle", 86401),
        ("db_connect_timeout", 0),
        ("db_connect_timeout", 61),
    ],
)
def test_invalid_database_pool_settings_are_rejected(
    field_name: str,
    invalid_value: int,
) -> None:
    with pytest.raises(ValidationError):
        _make_settings(**{field_name: invalid_value})


def test_production_rejects_db_echo_true() -> None:
    with pytest.raises(ValidationError, match="DB_ECHO"):
        _make_settings(
            app_env="production",
            debug=False,
            db_echo=True,
            database_url="postgresql+psycopg://prod:realpass@db.internal:5432/prod",
            cors_origins=["https://app.silverline.lk"],
        )


def test_production_rejects_enable_docs_true() -> None:
    with pytest.raises(ValidationError, match="ENABLE_DOCS"):
        _make_settings(
            app_env="production",
            debug=False,
            enable_docs=True,
            database_url="postgresql+psycopg://prod:realpass@db.internal:5432/prod",
            cors_origins=["https://app.silverline.lk"],
        )


@pytest.mark.parametrize(
    "bad_prod_db",
    [
        "postgresql+psycopg://silverline_app:change_me@db.internal:5432/silverline",
        "postgresql+psycopg://silverline_app@db.internal:5432/silverline",
        "postgresql+psycopg://silverline_app:@db.internal:5432/silverline",
    ],
)
def test_production_rejects_missing_or_placeholder_db_password(bad_prod_db: str) -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        _make_settings(
            app_env="production",
            debug=False,
            database_url=bad_prod_db,
            cors_origins=["https://app.silverline.lk"],
        )


@pytest.mark.parametrize(
    "bad_prod_origin",
    [
        "http://app.silverline.lk",
        "http://localhost:3000",
        "https://localhost:3000",
        "https://127.0.0.1:3000",
    ],
)
def test_production_rejects_non_https_or_localhost_cors_origins(bad_prod_origin: str) -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        _make_settings(
            app_env="production",
            debug=False,
            database_url="postgresql+psycopg://prod:realpass@db.internal:5432/prod",
            cors_origins=[bad_prod_origin],
        )


def test_jwt_secret_key_and_database_url_are_hidden_in_repr_and_model_dump() -> None:
    settings = _make_settings(
        database_url="postgresql+psycopg://silverline:TopSecretDbPw!@db.internal:5432/silverline",
        jwt_secret_key="SuperSensitiveJwtKey_1234567890_ABCDEF!",
        token_revocation_backend="redis",
        token_revocation_redis_url="rediss://:RedisSecretPw!@redis.internal:6379/0",
    )
    rendered_repr = repr(settings)
    dumped_dict = settings.model_dump()
    dumped_json = settings.model_dump_json()

    for secret_value in ("SuperSensitiveJwtKey", "TopSecretDbPw!", "RedisSecretPw!"):
        assert secret_value not in rendered_repr
        assert secret_value not in dumped_json

    for field_name in ("jwt_secret_key", "database_url", "token_revocation_redis_url"):
        assert field_name not in rendered_repr
        assert field_name not in dumped_dict
        assert field_name not in dumped_json


def test_jwt_settings_validation_and_normalization() -> None:
    settings = _make_settings(
        jwt_algorithm=" hs384 ",
        jwt_secret_key="A" * 16 + "b" * 16 + "12345678!@#$%^&*",
        jwt_access_token_expire_minutes=45,
        jwt_issuer="  silverline-api  ",
        jwt_audience="  silverline-staff  ",
    )
    assert settings.jwt_algorithm == "HS384"
    assert settings.jwt_access_token_expire_minutes == 45
    assert settings.jwt_issuer == "silverline-api"
    assert settings.jwt_audience == "silverline-staff"


@pytest.mark.parametrize(
    ("algorithm", "short_key", "valid_key"),
    [
        ("HS256", "A1!b" * 7 + "xyz", "A1!b" * 8),  # 31 vs 32 bytes
        ("HS384", "A1!b" * 11 + "xyz", "A1!b" * 12),  # 47 vs 48 bytes
        ("HS512", "A1!b" * 15 + "xyz", "A1!b" * 16),  # 63 vs 64 bytes
    ],
)
def test_jwt_secret_enforces_algorithm_specific_min_byte_length(
    algorithm: str,
    short_key: str,
    valid_key: str,
) -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        _make_settings(jwt_algorithm=algorithm, jwt_secret_key=short_key)

    valid = _make_settings(jwt_algorithm=algorithm, jwt_secret_key=valid_key)
    assert valid.jwt_algorithm == algorithm


@pytest.mark.parametrize(
    ("field_name", "invalid_value"),
    [
        ("jwt_secret_key", "too-short"),
        ("jwt_secret_key", "contains spaces " + "a" * 32),
        ("jwt_algorithm", "none"),
        ("jwt_algorithm", "RS256"),
        ("jwt_access_token_expire_minutes", 4),
        ("jwt_access_token_expire_minutes", 1441),
        ("jwt_issuer", "   "),
        ("jwt_audience", ""),
        ("token_revocation_backend", "sqlite"),
        ("auth_argon2_max_concurrency", 0),
        ("auth_argon2_max_concurrency", 33),
        ("auth_login_rate_limit_max_attempts", 0),
        ("auth_login_rate_limit_window_seconds", 5),
    ],
)
def test_invalid_jwt_settings_are_rejected(field_name: str, invalid_value: object) -> None:
    with pytest.raises(ValidationError):
        _make_settings(**{field_name: invalid_value})


@pytest.mark.parametrize("deployed_env", ["staging", "production"])
@pytest.mark.parametrize(
    "bad_deployed_jwt_secret",
    [
        "dev-only-insecure-jwt-secret-change-in-production-min32",
        "replace_with_a_strong_random_secret_at_least_32_characters_long",
        "change_me_production_secret_key_1234567890",
        "password_1234567890_ABCDEFGHIJ_!@#",
        "12345678" * 4,
        "a" * 40,
        "abcdefghijklmno12345678901234567",  # only 2 character classes
    ],
)
def test_staging_and_production_reject_weak_or_placeholder_jwt_secret(
    deployed_env: str,
    bad_deployed_jwt_secret: str,
) -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        _make_settings(
            app_env=deployed_env,
            debug=False,
            database_url="postgresql+psycopg://prod:realpass@db.internal:5432/prod",
            cors_origins=["https://app.silverline.lk"],
            jwt_secret_key=bad_deployed_jwt_secret,
        )


@pytest.mark.parametrize("deployed_env", ["staging", "production"])
def test_staging_and_production_reject_in_memory_token_revocation(deployed_env: str) -> None:
    with pytest.raises(ValidationError, match="TOKEN_REVOCATION_BACKEND"):
        _make_settings(
            app_env=deployed_env,
            debug=False,
            database_url="postgresql+psycopg://prod:realpass@db.internal:5432/prod",
            cors_origins=["https://app.silverline.lk"],
            token_revocation_backend="memory",
        )


@pytest.mark.parametrize(
    "bad_redis_url",
    [
        None,
        "",
        "http://redis.internal:6379/0",
        "redis://",
        "redis://redis host:6379/0",
    ],
)
def test_redis_revocation_backend_requires_valid_redis_url(bad_redis_url: str | None) -> None:
    with pytest.raises(ValidationError, match="TOKEN_REVOCATION_REDIS_URL"):
        _make_settings(
            token_revocation_backend="redis",
            token_revocation_redis_url=bad_redis_url,
        )


@pytest.mark.parametrize("deployed_env", ["staging", "production"])
@pytest.mark.parametrize(
    "weak_db_url",
    [
        "postgresql+psycopg://serviceflow_app:change_me@db.internal:5432/silverline",
        "postgresql+psycopg://serviceflow_app:secret@db.internal:5432/silverline",
        "postgresql+psycopg://serviceflow_app:password@db.internal:5432/silverline",
        "postgresql+psycopg://serviceflow_app:postgres@db.internal:5432/silverline",
        "postgresql+psycopg://serviceflow_app:short77@db.internal:5432/silverline",
        "postgresql+psycopg://serviceflow_app@db.internal:5432/silverline",
    ],
)
def test_staging_and_production_reject_weak_or_placeholder_db_passwords(
    deployed_env: str,
    weak_db_url: str,
) -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        _make_settings(
            app_env=deployed_env,
            debug=False,
            database_url=weak_db_url,
            cors_origins=["https://staging.silverline.lk"],
        )


@pytest.mark.parametrize("deployed_env", ["staging", "production"])
@pytest.mark.parametrize(
    "bad_origin",
    [
        "http://staging.silverline.lk",
        "http://localhost:3000",
        "https://localhost:3000",
        "https://127.0.0.1:3000",
    ],
)
def test_staging_and_production_reject_non_https_or_localhost_cors(
    deployed_env: str,
    bad_origin: str,
) -> None:
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        _make_settings(
            app_env=deployed_env,
            debug=False,
            cors_origins=[bad_origin],
        )


def test_development_still_allows_localhost_cors_and_local_db_defaults() -> None:
    dev = Settings(_env_file=None, app_env="development")
    assert dev.cors_origins == ["http://localhost:3000"]
    assert dev.token_revocation_backend == "memory"


def test_trusted_proxy_ips_parsing_and_validation() -> None:
    from_json = _make_settings(trusted_proxy_ips='["127.0.0.1", "10.0.0.0/8", "127.0.0.1/32"]')
    assert from_json.trusted_proxy_ips == ["127.0.0.1/32", "10.0.0.0/8"]

    from_csv = _make_settings(trusted_proxy_ips="192.168.1.10, ::1")
    assert from_csv.trusted_proxy_ips == ["192.168.1.10/32", "::1/128"]

    with pytest.raises(ValidationError, match="TRUSTED_PROXY_IPS"):
        _make_settings(trusted_proxy_ips=["not-an-ip"])


def test_settings_validation_errors_never_expose_secret_values() -> None:
    cases = [
        (
            {
                "app_env": "staging",
                "jwt_secret_key": "dev-only-LeakedJwtSecretProbe999-placeholder",
            },
            "LeakedJwtSecretProbe999",
        ),
        (
            {
                "database_url": "mysql://u:LeakedDbPassProbe888@db.internal/app",
            },
            "LeakedDbPassProbe888",
        ),
        (
            {
                "token_revocation_backend": "redis",
                "token_revocation_redis_url": "http://u:LeakedRedisProbe777@redis.internal:6379",
            },
            "LeakedRedisProbe777",
        ),
    ]
    for overrides, secret_probe in cases:
        with pytest.raises(ValidationError) as exc_info:
            _make_settings(**overrides)
        assert secret_probe not in str(exc_info.value)
