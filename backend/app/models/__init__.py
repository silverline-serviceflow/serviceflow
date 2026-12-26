"""SQLAlchemy ORM models package for finalized shared schema tables.

Register the domain tables and security mappings on the same metadata.
"""

from app.models import domain
from app.models.security import AppUser, AuditLog, Role, UserRole

__all__ = ["AppUser", "AuditLog", "Role", "UserRole", "domain"]
