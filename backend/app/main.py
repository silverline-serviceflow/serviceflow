"""FastAPI application entrypoint for Silverline ServiceFlow."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, AuthNoStoreMiddleware, RequestIDMiddleware
from app.core.security import (
    configure_argon2_limiter,
    configure_failed_login_tracker,
    configure_login_rate_limiter,
    configure_token_revocation_store,
)
from app.core.versioning import API_VERSION_HEADER, DEPRECATION_HEADER, SUNSET_HEADER
from app.db.session import dispose_engine


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Application startup/shutdown lifecycle hook."""
    try:
        yield
    finally:
        dispose_engine()


def create_application(settings: Settings | None = None) -> FastAPI:
    """Create and configure a FastAPI instance (useful for runtime and tests)."""
    resolved_settings = settings or get_settings()
    configure_logging(
        debug=resolved_settings.debug,
        log_level=resolved_settings.effective_log_level,
        log_format=resolved_settings.effective_log_format,
    )
    configure_argon2_limiter(
        max_concurrency=resolved_settings.auth_argon2_max_concurrency,
        acquire_timeout_seconds=resolved_settings.auth_argon2_acquire_timeout_seconds,
    )
    configure_token_revocation_store(
        max_entries=resolved_settings.token_revocation_max_entries,
    )
    configure_login_rate_limiter(
        max_attempts=resolved_settings.auth_login_rate_limit_max_attempts,
        max_ip_attempts=resolved_settings.auth_login_rate_limit_ip_max_attempts,
        window_seconds=resolved_settings.auth_login_rate_limit_window_seconds,
        max_buckets=resolved_settings.auth_login_rate_limit_max_buckets,
    )
    configure_failed_login_tracker(
        max_attempts=resolved_settings.failed_login_max_attempts,
        window_seconds=resolved_settings.failed_login_window_seconds,
        lockout_seconds=resolved_settings.failed_login_lockout_seconds,
    )

    docs_enabled = resolved_settings.docs_enabled
    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        lifespan=lifespan,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )

    if resolved_settings.cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=resolved_settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "Accept", REQUEST_ID_HEADER],
            expose_headers=[
                REQUEST_ID_HEADER,
                API_VERSION_HEADER,
                DEPRECATION_HEADER,
                SUNSET_HEADER,
            ],
        )

    # Wrap all /api/v1/auth/* responses (including central exception handlers) with no-store.
    application.add_middleware(
        AuthNoStoreMiddleware,
        auth_prefix=f"{resolved_settings.api_v1_prefix}/auth",
    )
    # Added after CORSMiddleware so RequestIDMiddleware wraps CORS and tags preflight responses.
    application.add_middleware(RequestIDMiddleware)

    register_exception_handlers(application)

    # Root-level operational probes
    application.include_router(health_router)
    # Versioned REST API
    application.include_router(api_router, prefix=resolved_settings.api_v1_prefix)

    return application


app = create_application()
