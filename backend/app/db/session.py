"""SQLAlchemy 2.x engine and request-scoped session management."""

import logging
from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create and cache the SQLAlchemy engine using application settings."""
    settings = get_settings()
    return create_engine(
        settings.database_url,
        echo=settings.db_echo,
        hide_parameters=True,
        pool_pre_ping=True,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout,
        pool_recycle=settings.db_pool_recycle,
        connect_args={"connect_timeout": settings.db_connect_timeout},
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Create and cache the SQLAlchemy sessionmaker bound to the app engine."""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )


def dispose_engine() -> None:
    """Dispose the cached SQLAlchemy engine (if initialized) and clear caches."""
    try:
        cache_info = getattr(get_engine, "cache_info", None)
        if callable(cache_info) and cache_info().currsize > 0:
            engine = get_engine()
            engine.dispose()
    finally:
        clear_session_factory = getattr(get_session_factory, "cache_clear", None)
        if callable(clear_session_factory):
            clear_session_factory()
        clear_engine = getattr(get_engine, "cache_clear", None)
        if callable(clear_engine):
            clear_engine()


def get_db_session() -> Generator[Session, None, None]:
    """Yield a request-scoped database session with rollback on failure."""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        try:
            session.rollback()
        except SQLAlchemyError as rollback_exc:
            logger.warning(
                "Database session rollback failed after error (%s).",
                type(rollback_exc).__name__,
            )
        raise
    finally:
        session.close()


def check_database_connectivity() -> bool:
    """Execute a lightweight SELECT 1 probe without leaking connection details."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except (SQLAlchemyError, OSError) as exc:
        logger.warning(
            "Database connectivity check failed (%s).",
            type(exc).__name__,
        )
        return False
