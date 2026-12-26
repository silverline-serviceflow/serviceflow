"""SQLAlchemy 2.x ORM models for the four finalized M3 security and audit tables.

Matches docs/database/schema-baseline.md and the finalized database design baseline:
- app_user
- role
- user_role
- audit_log

Note: Alembic baseline migrations and role seeding are owned by the Team Lead (M1-05).
No unapproved tables (such as JWT revocation or failed-login tracking) are defined here.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    desc,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

_JSONB_TYPE = JSONB().with_variant(JSON(), "sqlite")
_INET_TYPE = INET().with_variant(String(45), "sqlite")


class AppUser(Base):
    """Internal staff application user (`app_user`)."""

    __tablename__ = "app_user"
    __table_args__ = (
        Index("uq_app_user_email_ci", func.lower(text("email")), unique=True),
        Index("uq_app_user_username_ci", func.lower(text("username")), unique=True),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    full_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    username: Mapped[str] = mapped_column(String(60), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("TRUE"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.current_timestamp(),
    )
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user_roles: Mapped[list["UserRole"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
    )


class Role(Base):
    """Standard internal application role (`role`)."""

    __tablename__ = "role"
    __table_args__ = (
        CheckConstraint(
            "role_name IN ('MANAGER', 'TECHNICIAN', 'FRONT_DESK')",
            name="role_name_allowed",
        ),
    )

    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    role_name: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    user_roles: Mapped[list["UserRole"]] = relationship(back_populates="role")


class UserRole(Base):
    """Many-to-many junction table connecting `app_user` and `role` (`user_role`)."""

    __tablename__ = "user_role"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="CASCADE"),
        primary_key=True,
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("role.role_id", ondelete="RESTRICT"),
        primary_key=True,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.current_timestamp(),
    )

    user: Mapped["AppUser"] = relationship(back_populates="user_roles")
    role: Mapped["Role"] = relationship(back_populates="user_roles")


class AuditLog(Base):
    """Append-only security and operational audit trail (`audit_log`)."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index(
            "idx_audit_log_entity_created_at",
            "entity_type",
            "entity_id",
            desc("created_at"),
        ),
        Index(
            "idx_audit_log_actor_created_at",
            "actor_user_id",
            desc("created_at"),
        ),
    )

    audit_log_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("app_user.user_id", ondelete="RESTRICT"),
        nullable=True,
    )
    action_type: Mapped[str] = mapped_column(String(50), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    old_values: Mapped[dict[str, Any] | None] = mapped_column(_JSONB_TYPE, nullable=True)
    new_values: Mapped[dict[str, Any] | None] = mapped_column(_JSONB_TYPE, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(_INET_TYPE, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=func.current_timestamp(),
    )
