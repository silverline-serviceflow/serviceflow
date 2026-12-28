"""Business logic for M6-06 technician parts consumption recording and role-scoped retrieval."""

import logging
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.core.rbac import Permission, StaffRole, has_all_permissions, has_any_role
from app.repositories.part_consumptions import (
    IssueItemOutstandingRecord,
    PartConsumptionRecord,
    SqlAlchemyPartConsumptionRepository,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.schemas.part_consumptions import (
    MAX_CONSUMPTION_NOTE_LENGTH,
    MAX_CONSUMPTION_QUANTITY,
    MAX_REFERENCE_CODE_LENGTH,
)

logger = logging.getLogger(__name__)


def _has_control_characters(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _require_consumption_recorder(actor: StaffUserRecord) -> None:
    """Enforce active Technician with Permission.PARTS_CONSUMPTION_RECORD at the service layer."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active technicians can record parts consumption.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_any_role(actor.roles, (StaffRole.TECHNICIAN,)) or not has_all_permissions(
        actor.roles,
        (Permission.PARTS_CONSUMPTION_RECORD,),
    ):
        raise ForbiddenError(
            "Only authorized technicians can record parts consumption.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _require_consumption_viewer(actor: StaffUserRecord) -> None:
    """Enforce active Manager or Technician with Permission.PARTS_CONSUMPTION_VIEW."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active authorized staff can view parts consumption records.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_all_permissions(actor.roles, (Permission.PARTS_CONSUMPTION_VIEW,)):
        raise ForbiddenError(
            "You do not have permission to view parts consumption records.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _validate_consumed_quantity(quantity: Decimal) -> Decimal:
    if isinstance(quantity, bool) or not isinstance(quantity, Decimal) or not quantity.is_finite():
        raise BusinessRuleError(
            "Consumed quantity must be a finite decimal greater than zero.",
            code="INVALID_CONSUMED_QUANTITY",
        )
    if quantity <= Decimal("0"):
        raise BusinessRuleError(
            "Consumed quantity must be greater than zero.",
            code="INVALID_CONSUMED_QUANTITY",
        )
    if quantity > MAX_CONSUMPTION_QUANTITY:
        raise BusinessRuleError(
            f"Consumed quantity cannot exceed {MAX_CONSUMPTION_QUANTITY}.",
            code="INVALID_CONSUMED_QUANTITY",
        )
    exponent = quantity.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -3:
        raise BusinessRuleError(
            "Consumed quantity supports at most 3 decimal places.",
            code="INVALID_CONSUMED_QUANTITY",
        )
    return quantity


def _validate_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str) or _has_control_characters(notes):
        raise BusinessRuleError(
            "Consumption notes must not contain control characters.",
            code="INVALID_CONSUMPTION_NOTES",
        )
    cleaned = notes.strip()
    if len(cleaned) > MAX_CONSUMPTION_NOTE_LENGTH:
        raise BusinessRuleError(
            f"Consumption notes cannot exceed {MAX_CONSUMPTION_NOTE_LENGTH} characters.",
            code="INVALID_CONSUMPTION_NOTES",
        )
    if cleaned.upper().startswith("[REF:"):
        raise BusinessRuleError(
            "Consumption notes must not start with the reserved '[REF:' prefix.",
            code="INVALID_CONSUMPTION_NOTES",
        )
    return cleaned or None


def _validate_reference_code(reference_code: str | None) -> str | None:
    if reference_code is None:
        return None
    if not isinstance(reference_code, str) or _has_control_characters(reference_code):
        raise BusinessRuleError(
            "Reference code is invalid.",
            code="INVALID_REFERENCE_CODE",
        )
    cleaned = reference_code.strip().upper()
    if not cleaned or len(cleaned) > MAX_REFERENCE_CODE_LENGTH or "[" in cleaned or "]" in cleaned:
        raise BusinessRuleError(
            "Reference code is invalid.",
            code="INVALID_REFERENCE_CODE",
        )
    return cleaned


class PartConsumptionService:
    """Service orchestrating technician parts consumption recording and role-scoped retrieval."""

    def __init__(
        self,
        consumption_repo: SqlAlchemyPartConsumptionRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._consumption_repo = consumption_repo
        self._audit_repo = audit_repo

    def _resolve_viewer_technician_scope(self, actor: StaffUserRecord) -> UUID | None:
        """Return None for Managers (org-wide view) or caller's technician_id for Technicians."""
        if has_any_role(actor.roles, (StaffRole.MANAGER,)):
            return None
        profile = self._consumption_repo.get_technician_by_user_id(actor.user_id)
        if profile is None:
            raise ForbiddenError(
                "A technician profile is required to view parts consumption records.",
                code="TECHNICIAN_PROFILE_REQUIRED",
            )
        return profile.technician_id

    def record_consumption(
        self,
        *,
        actor: StaffUserRecord,
        issue_item_id: UUID,
        consumed_quantity: Decimal,
        job_id: UUID | None = None,
        notes: str | None = None,
        reference_code: str | None = None,
        client_ip: str | None = None,
    ) -> PartConsumptionRecord:
        """Record consumption of an issued part line by the owning technician."""
        _require_consumption_recorder(actor)
        validated_qty = _validate_consumed_quantity(consumed_quantity)
        cleaned_notes = _validate_notes(notes)
        cleaned_ref = _validate_reference_code(reference_code)

        def _record_audit(created: PartConsumptionRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="PART_CONSUMED",
                    entity_type="part_consumption",
                    entity_id=created.consumption_id,
                    new_values={
                        "issue_item_id": str(created.issue_item_id),
                        "part_issue_id": str(created.part_issue_id),
                        "job_id": str(created.job_id),
                        "part_id": str(created.part_id),
                        "consumed_by_technician_id": str(created.consumed_by_technician_id),
                        "recorded_by_user_id": str(actor.user_id),
                        "consumed_quantity": str(created.consumed_quantity),
                        "total_consumed_quantity": str(created.total_consumed_quantity),
                        "outstanding_quantity": str(created.outstanding_quantity),
                        "movement_id": str(created.movement_id) if created.movement_id else None,
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        created = self._consumption_repo.create(
            technician_user_id=actor.user_id,
            issue_item_id=issue_item_id,
            consumed_quantity=validated_qty,
            expected_job_id=job_id,
            notes=cleaned_notes,
            reference_code=cleaned_ref,
            audit_callback=_record_audit,
        )
        logger.info(
            "Parts consumption recorded: consumption_id=%s issue_item_id=%s qty=%s tech_id=%s",
            created.consumption_id,
            created.issue_item_id,
            created.consumed_quantity,
            created.consumed_by_technician_id,
        )
        return created

    def list_consumptions(
        self,
        *,
        actor: StaffUserRecord,
        issue_item_id: UUID | None = None,
        part_issue_id: UUID | None = None,
        job_id: UUID | None = None,
        technician_id: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartConsumptionRecord], int]:
        """List consumption history (own records for Technicians, org-wide for Managers)."""
        _require_consumption_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        if scoped_tech_id is not None:
            if technician_id is not None and technician_id != scoped_tech_id:
                raise ForbiddenError(
                    "Technicians may only view consumption records for their own issued parts.",
                    code="CROSS_TECHNICIAN_ACCESS_FORBIDDEN",
                )
            effective_tech_id: UUID | None = scoped_tech_id
        else:
            effective_tech_id = technician_id

        return self._consumption_repo.list_consumptions(
            technician_id=effective_tech_id,
            issue_item_id=issue_item_id,
            part_issue_id=part_issue_id,
            job_id=job_id,
            page=page,
            page_size=page_size,
        )

    def get_consumption(
        self,
        *,
        actor: StaffUserRecord,
        consumption_id: UUID,
    ) -> PartConsumptionRecord:
        """Retrieve a consumption record (own for Technicians, org-wide for Managers)."""
        _require_consumption_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        record = self._consumption_repo.get_by_id(
            consumption_id,
            technician_id=scoped_tech_id,
        )
        if record is None:
            raise NotFoundError(
                "Parts consumption record not found.",
                code="PART_CONSUMPTION_NOT_FOUND",
            )
        return record

    def get_issue_item_outstanding(
        self,
        *,
        actor: StaffUserRecord,
        issue_item_id: UUID,
    ) -> IssueItemOutstandingRecord:
        """Retrieve outstanding issued quantity for an issue line (role-scoped)."""
        _require_consumption_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        summary = self._consumption_repo.get_issue_item_outstanding(
            issue_item_id,
            technician_id=scoped_tech_id,
        )
        if summary is None:
            raise NotFoundError(
                "Issued part line item not found.",
                code="ISSUE_ITEM_NOT_FOUND",
            )
        return summary
