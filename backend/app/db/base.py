"""Shared SQLAlchemy 2.x declarative Base for Alembic and future ORM models."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base class for all approved SQLAlchemy ORM models.

    Business tables are intentionally omitted during project initialization.
    Schema baseline and migrations are coordinated by the team leader.
    """
