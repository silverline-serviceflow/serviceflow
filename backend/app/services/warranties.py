"""Business logic for warranty registration, updates, and validity checks (M5-08 / KAN-324)."""

from datetime import UTC, date, datetime
from uuid import UUID

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.models.service_job import JobStatus
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.repositories.warranties import (
    WarrantyRecord,
    WarrantyRepository,
    WarrantyStatus,
    WarrantyTargetGateway,
    WarrantyType,
)

_WARRANTY_TRANSITIONS: dict[WarrantyStatus, frozenset[WarrantyStatus]] = {
    WarrantyStatus.ACTIVE: frozenset(
        {WarrantyStatus.CLAIMED, WarrantyStatus.EXPIRED, WarrantyStatus.VOID}
    ),
    WarrantyStatus.CLAIMED: frozenset(),
    WarrantyStatus.EXPIRED: frozenset(),
    WarrantyStatus.VOID: frozenset(),
}


class WarrantyService:
    """Authorized operations for registering, updating, and checking warranties."""

    def __init__(
        self,
        warranty_repo: WarrantyRepository,
        target_gateway: WarrantyTargetGateway,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._warranties = warranty_repo
        self._targets = target_gateway
        self._audit_repo = audit_repo

    @staticmethod
    def _validate_dates(warranty_start: date, warranty_end: date) -> None:
        if warranty_end < warranty_start:
            raise BusinessRuleError(
                "warranty_end must be on or after warranty_start.",
                code="INVALID_DATE_RANGE",
            )

    def create_warranty(
        self,
        *,
        actor: StaffUserRecord,
        device_id: UUID | None,
        service_job_id: UUID | None,
        warranty_type: WarrantyType,
        warranty_start: date,
        warranty_end: date,
        terms: str | None = None,
        warranty_status: WarrantyStatus = WarrantyStatus.ACTIVE,
        client_ip: str | None = None,
    ) -> WarrantyRecord:
        """Create a warranty linked to a device and/or a non-cancelled service job.

        Warranties may be added before or after job closure (`COMPLETED` / `CLOSED`).
        """
        if device_id is None and service_job_id is None:
            raise BusinessRuleError(
                "At least one of device_id or service_job_id is required.",
                code="WARRANTY_TARGET_REQUIRED",
            )
        if warranty_status != WarrantyStatus.ACTIVE:
            raise BusinessRuleError(
                "New warranties must start in ACTIVE status.",
                code="INVALID_WARRANTY_STATUS",
            )
        self._validate_dates(warranty_start, warranty_end)

        if device_id is not None and not self._targets.device_exists(device_id):
            raise NotFoundError("Device not found.", code="DEVICE_NOT_FOUND")
        if service_job_id is not None:
            job_status = self._targets.get_job_status(service_job_id)
            if job_status is None:
                raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
            if job_status == JobStatus.CANCELLED:
                raise BusinessRuleError(
                    "Cannot create a warranty for a cancelled service job.",
                    code="INVALID_JOB_STATUS",
                )

        created = self._warranties.create(
            device_id=device_id,
            service_job_id=service_job_id,
            warranty_type=warranty_type,
            warranty_start=warranty_start,
            warranty_end=warranty_end,
            terms=terms,
            warranty_status=warranty_status,
        )
        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="WARRANTY_CREATED",
                entity_type="warranty",
                entity_id=created.warranty_id,
                new_values={
                    "device_id": str(device_id) if device_id else None,
                    "service_job_id": str(service_job_id) if service_job_id else None,
                    "warranty_type": created.warranty_type.value,
                    "warranty_start": created.warranty_start.isoformat(),
                    "warranty_end": created.warranty_end.isoformat(),
                    "warranty_status": created.warranty_status.value,
                },
                ip_address=client_ip,
            )
        return created

    def get_warranty(self, warranty_id: UUID) -> WarrantyRecord:
        """Fetch a single warranty record or raise 404."""
        record = self._warranties.get_by_id(warranty_id)
        if record is None:
            raise NotFoundError("Warranty record not found.", code="WARRANTY_NOT_FOUND")
        return record

    def list_warranties(
        self,
        *,
        device_id: UUID | None = None,
        service_job_id: UUID | None = None,
        warranty_type: WarrantyType | None = None,
        warranty_status: WarrantyStatus | None = None,
        active_on: date | None = None,
    ) -> list[WarrantyRecord]:
        """List warranties matching optional filters."""
        return self._warranties.list_warranties(
            device_id=device_id,
            service_job_id=service_job_id,
            warranty_type=warranty_type,
            warranty_status=warranty_status,
            active_on=active_on,
        )

    def list_job_warranties(self, job_id: UUID) -> list[WarrantyRecord]:
        """List all warranties linked to an existing service job."""
        if self._targets.get_job_status(job_id) is None:
            raise NotFoundError("Service job not found.", code="SERVICE_JOB_NOT_FOUND")
        return self._warranties.list_warranties(service_job_id=job_id)

    def list_device_warranties(self, device_id: UUID) -> list[WarrantyRecord]:
        """List all warranties linked to an existing device."""
        if not self._targets.device_exists(device_id):
            raise NotFoundError("Device not found.", code="DEVICE_NOT_FOUND")
        return self._warranties.list_warranties(device_id=device_id)

    def check_warranty(
        self,
        warranty_id: UUID,
        *,
        on_date: date | None = None,
    ) -> tuple[WarrantyRecord, date, bool]:
        """Return whether a warranty is ACTIVE and covers `on_date` (defaults to today UTC)."""
        record = self.get_warranty(warranty_id)
        checked_on = on_date if on_date is not None else datetime.now(UTC).date()
        is_active = (
            record.warranty_status == WarrantyStatus.ACTIVE
            and record.warranty_start <= checked_on <= record.warranty_end
        )
        return record, checked_on, is_active

    def update_warranty(
        self,
        *,
        actor: StaffUserRecord,
        warranty_id: UUID,
        update_warranty_start: bool = False,
        warranty_start: date | None = None,
        update_warranty_end: bool = False,
        warranty_end: date | None = None,
        update_terms: bool = False,
        terms: str | None = None,
        update_warranty_status: bool = False,
        warranty_status: WarrantyStatus | None = None,
        client_ip: str | None = None,
    ) -> WarrantyRecord:
        """Update dates, terms, or status on an ACTIVE warranty."""
        if not any(
            (update_warranty_start, update_warranty_end, update_terms, update_warranty_status)
        ):
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="EMPTY_UPDATE",
            )

        previous = self.get_warranty(warranty_id)
        if previous.warranty_status != WarrantyStatus.ACTIVE:
            raise BusinessRuleError(
                f"A warranty in status {previous.warranty_status} cannot be modified.",
                code="INVALID_WARRANTY_STATUS",
            )

        if update_warranty_start and warranty_start is None:
            raise BusinessRuleError("warranty_start cannot be cleared.", code="INVALID_DATE_RANGE")
        if update_warranty_end and warranty_end is None:
            raise BusinessRuleError("warranty_end cannot be cleared.", code="INVALID_DATE_RANGE")
        if update_warranty_status and warranty_status is None:
            raise BusinessRuleError(
                "warranty_status cannot be cleared.", code="INVALID_WARRANTY_STATUS"
            )

        merged_start = (
            warranty_start
            if update_warranty_start and warranty_start is not None
            else previous.warranty_start
        )
        merged_end = (
            warranty_end
            if update_warranty_end and warranty_end is not None
            else previous.warranty_end
        )
        merged_terms = terms if update_terms else previous.terms
        merged_status = (
            warranty_status
            if update_warranty_status and warranty_status is not None
            else previous.warranty_status
        )

        self._validate_dates(merged_start, merged_end)
        if update_warranty_status and merged_status != previous.warranty_status:
            if merged_status not in _WARRANTY_TRANSITIONS[previous.warranty_status]:
                raise BusinessRuleError(
                    f"Cannot transition warranty from {previous.warranty_status} "
                    f"to {merged_status}.",
                    code="INVALID_WARRANTY_STATUS",
                )

        updated = self._warranties.update(
            warranty_id,
            warranty_start=merged_start,
            warranty_end=merged_end,
            terms=merged_terms,
            warranty_status=merged_status,
            expected_status=WarrantyStatus.ACTIVE,
        )
        if updated is None:
            raise NotFoundError("Warranty record not found.", code="WARRANTY_NOT_FOUND")

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="WARRANTY_UPDATED",
                entity_type="warranty",
                entity_id=warranty_id,
                old_values={
                    "warranty_start": previous.warranty_start.isoformat(),
                    "warranty_end": previous.warranty_end.isoformat(),
                    "warranty_status": previous.warranty_status.value,
                },
                new_values={
                    "warranty_start": updated.warranty_start.isoformat(),
                    "warranty_end": updated.warranty_end.isoformat(),
                    "warranty_status": updated.warranty_status.value,
                },
                ip_address=client_ip,
            )
        return updated
