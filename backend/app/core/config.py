"""Environment-driven application settings using Pydantic Settings."""

import json
from functools import lru_cache
from typing import Literal
from urllib.parse import unquote, urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "staging", "production", "test"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
LogFormat = Literal["text", "json"]

_LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}
_PLACEHOLDER_DB_PASSWORDS = {"change_me"}


def _has_control_or_whitespace(value: str) -> bool:
    return any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _validate_port(netloc: str, parsed_port: int | None, context_label: str) -> int | None:
    host_port = netloc.rsplit("@", 1)[-1]
    if host_port.endswith(":"):
        raise ValueError(f"{context_label} must not contain an empty port.")
    if parsed_port is not None and not (1 <= parsed_port <= 65535):
        raise ValueError(f"{context_label} port must be between 1 and 65535.")
    return parsed_port


def _validate_cors_origin(origin: str) -> str:
    if "*" in origin:
        raise ValueError("Wildcard '*' CORS origin is not allowed when credentials are enabled.")
    if _has_control_or_whitespace(origin):
        raise ValueError(
            f"Malformed CORS origin {origin!r}: whitespace and control characters are not allowed."
        )
    if "?" in origin or "#" in origin:
        raise ValueError(
            f"Invalid CORS origin {origin!r}: query strings and fragments are not allowed."
        )

    try:
        parsed = urlsplit(origin)
    except ValueError as exc:
        raise ValueError(f"Malformed CORS origin {origin!r}.") from exc

    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        raise ValueError(f"Invalid CORS origin {origin!r}: scheme must be 'http' or 'https'.")
    if not parsed.netloc:
        raise ValueError(f"Malformed CORS origin {origin!r}: missing host.")
    if parsed.username is not None or parsed.password is not None or "@" in parsed.netloc:
        raise ValueError(f"Invalid CORS origin {origin!r}: embedded credentials are not allowed.")
    if parsed.path or parsed.query or parsed.fragment:
        raise ValueError(
            f"Invalid CORS origin {origin!r}: paths, queries, and fragments are not allowed "
            "(omit trailing '/')."
        )

    hostname = parsed.hostname
    if not hostname:
        raise ValueError(f"Malformed CORS origin {origin!r}: missing hostname.")

    try:
        raw_port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid port in CORS origin {origin!r}.") from exc

    port = _validate_port(parsed.netloc, raw_port, f"CORS origin {origin!r}")
    host_part = f"[{hostname}]" if ":" in hostname else hostname
    canonical_netloc = f"{host_part}:{port}" if port is not None else host_part
    if parsed.netloc.lower() != canonical_netloc:
        raise ValueError(f"Malformed CORS origin {origin!r}: invalid host or port format.")

    return f"{scheme}://{canonical_netloc}"


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="Silverline ServiceFlow API")
    app_env: AppEnv = Field(default="development")
    app_version: str = Field(default="0.1.0")
    api_v1_prefix: str = Field(default="/api/v1")
    debug: bool = Field(default=False)
    log_level: LogLevel | None = Field(default=None)
    log_format: LogFormat | None = Field(default=None)
    enable_docs: bool | None = Field(default=None)

    database_url: str = Field(
        default="postgresql+psycopg://serviceflow_app:change_me@localhost:5432/silverline_serviceflow",
        min_length=1,
        repr=False,
    )
    db_echo: bool = Field(default=False)
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)
    db_pool_timeout: int = Field(default=30, ge=1, le=120)
    db_pool_recycle: int = Field(default=1800, ge=60, le=86400)
    db_connect_timeout: int = Field(default=5, ge=1, le=60)

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @field_validator("app_env", mode="before")
    @classmethod
    def normalize_app_env(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped.upper() if stripped else None
        return value

    @field_validator("log_format", mode="before")
    @classmethod
    def normalize_log_format(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped.lower() if stripped else None
        return value

    @field_validator("app_name", "app_version")
    @classmethod
    def validate_non_empty_metadata(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Setting value must not be blank.")
        return stripped

    @field_validator("api_v1_prefix")
    @classmethod
    def validate_api_v1_prefix(cls, prefix: str) -> str:
        stripped = prefix.strip()
        if not stripped or _has_control_or_whitespace(stripped):
            raise ValueError("API_V1_PREFIX must not be blank or contain whitespace.")
        if not stripped.startswith("/") or stripped == "/" or stripped.endswith("/"):
            raise ValueError(
                "API_V1_PREFIX must start with '/' and must not end with '/' (e.g. '/api/v1')."
            )
        return stripped

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                try:
                    parsed = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        "CORS_ORIGINS JSON value must be a valid JSON list of origin strings."
                    ) from exc
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of origins.")
                if any(not isinstance(origin, str) for origin in parsed):
                    raise ValueError("CORS_ORIGINS JSON list entries must be strings.")
                return [origin.strip() for origin in parsed if origin.strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            if any(not isinstance(origin, str) for origin in value):
                raise ValueError("CORS_ORIGINS list entries must be strings.")
            return [origin.strip() for origin in value if origin.strip()]
        raise ValueError("Invalid CORS_ORIGINS configuration.")

    @field_validator("cors_origins")
    @classmethod
    def validate_cors_origins(cls, origins: list[str]) -> list[str]:
        validated = [_validate_cors_origin(origin) for origin in origins]
        return list(dict.fromkeys(validated))

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, url: str) -> str:
        stripped = url.strip()
        if not stripped or _has_control_or_whitespace(stripped):
            raise ValueError(
                "DATABASE_URL must be a valid PostgreSQL connection string without whitespace."
            )

        if stripped.startswith("postgresql://"):
            normalized = f"postgresql+psycopg://{stripped.removeprefix('postgresql://')}"
        elif stripped.startswith("postgresql+psycopg://"):
            normalized = stripped
        else:
            raise ValueError(
                "DATABASE_URL must use 'postgresql+psycopg://' or 'postgresql://' "
                "(automatically normalized to 'postgresql+psycopg://' for Psycopg 3)."
            )

        try:
            parsed = urlsplit(normalized)
        except ValueError as exc:
            raise ValueError("DATABASE_URL is malformed.") from exc

        if not parsed.hostname:
            raise ValueError("DATABASE_URL must include a database hostname.")

        try:
            raw_port = parsed.port
        except ValueError as exc:
            raise ValueError("DATABASE_URL contains an invalid port.") from exc

        _validate_port(parsed.netloc, raw_port, "DATABASE_URL")

        if not parsed.path.strip("/"):
            raise ValueError("DATABASE_URL must include a database name.")

        return normalized

    @model_validator(mode="after")
    def validate_production_guardrails(self) -> "Settings":
        if self.app_env != "production":
            return self

        if self.debug:
            raise ValueError("DEBUG must be false when APP_ENV is 'production'.")

        if self.enable_docs is True:
            raise ValueError("ENABLE_DOCS cannot be true when APP_ENV is 'production'.")

        if self.db_echo:
            raise ValueError("DB_ECHO must be false when APP_ENV is 'production'.")

        parsed_db = urlsplit(self.database_url)
        db_password = unquote(parsed_db.password) if parsed_db.password is not None else ""
        if not db_password or db_password in _PLACEHOLDER_DB_PASSWORDS:
            raise ValueError(
                "DATABASE_URL must configure a non-placeholder password when APP_ENV is "
                "'production'."
            )

        for origin in self.cors_origins:
            parsed_origin = urlsplit(origin)
            if parsed_origin.scheme != "https":
                raise ValueError(
                    f"CORS_ORIGINS entry {origin!r} must use 'https://' in production."
                )
            if parsed_origin.hostname in _LOCAL_HOSTNAMES:
                raise ValueError(
                    f"CORS_ORIGINS entry {origin!r} cannot target localhost in production."
                )

        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"

    @property
    def docs_enabled(self) -> bool:
        if self.enable_docs is not None:
            return self.enable_docs
        return self.app_env in {"development", "test"}

    @property
    def effective_log_level(self) -> LogLevel:
        if self.log_level is not None:
            return self.log_level
        return "DEBUG" if self.debug else "INFO"

    @property
    def effective_log_format(self) -> LogFormat:
        if self.log_format is not None:
            return self.log_format
        return "json" if self.app_env in {"staging", "production"} else "text"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance for the current process."""
    return Settings()
