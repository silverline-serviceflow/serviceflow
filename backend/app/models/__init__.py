"""SQLAlchemy ORM models package for finalized shared schema tables.

Currently registers the four finalized M3 security & audit tables:
`app_user`, `role`, `user_role`, and `audit_log`.
"""

from app.models.security import AppUser, AuditLog, Role, UserRole

__all__ = ["AppUser", "AuditLog", "Role", "UserRole"]
