"""Shared SQLAlchemy 2.x declarative Base for Alembic and future ORM models."""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

NAMING_CONVENTION: dict[str, str] = {
    "ix": "idx_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for all approved SQLAlchemy ORM models.

    Uses the naming conventions from docs/database/schema-baseline.md.
    Business tables are intentionally omitted during project initialization.
    Schema baseline and migrations are coordinated by the team leader.
    """

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
