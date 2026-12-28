"""SQLAlchemy ORM models package for finalized shared schema tables.

Register the domain tables and security mappings on the same metadata.
"""

from app.models import domain
from app.models.customer import Customer
from app.models.device import Device
from app.models.diagnosis import Diagnosis
from app.models.job_handover import JobHandover
from app.models.job_status_history import JobStatusHistory
from app.models.security import AppUser, AuditLog, Role, UserRole
from app.models.service_job import ServiceJob
from app.models.service_request import ServiceRequest

__all__ = [
    "AppUser",
    "AuditLog",
    "Customer",
    "Device",
    "Diagnosis",
    "JobHandover",
    "JobStatusHistory",
    "Role",
    "ServiceJob",
    "ServiceRequest",
    "UserRole",
    "domain",
]
