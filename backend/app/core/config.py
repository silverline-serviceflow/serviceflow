"""Environment-driven application settings using Pydantic Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="Silverline ServiceFlow API")
    app_env: Literal["development", "staging", "production", "test"] = Field(
        default="development"
    )
    app_version: str = Field(default="0.1.0")
    api_v1_prefix: str = Field(default="/api/v1")
    debug: bool = Field(default=False)

    database_url: str = Field(
        default="postgresql+psycopg://silverline_app:change_me@localhost:5432/silverline",
        min_length=1,
    )

    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("CORS_ORIGINS JSON value must be a list of origins.")
                return [str(origin).strip() for origin in parsed if str(origin).strip()]
            return [origin.strip() for origin in stripped.split(",") if origin.strip()]
        if isinstance(value, list):
            return [str(origin).strip() for origin in value if str(origin).strip()]
        raise ValueError("Invalid CORS_ORIGINS configuration.")

    @field_validator("cors_origins")
    @classmethod
    def forbid_wildcard_origin(cls, origins: list[str]) -> list[str]:
        if "*" in origins:
            raise ValueError(
                "Wildcard '*' CORS origin is not allowed when credentials are enabled."
            )
        return origins

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, url: str) -> str:
        allowed_prefixes = ("postgresql+psycopg://", "postgresql://")
        if not url.startswith(allowed_prefixes):
            raise ValueError(
                "DATABASE_URL must use a PostgreSQL connection string "
                "(recommended: postgresql+psycopg://...)."
            )
        return url


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance for the current process."""
    return Settings()
