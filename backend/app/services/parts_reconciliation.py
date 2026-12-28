"""Business logic for M6-08 outstanding custody, reconciliation, and job-closure gate."""

import logging
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ConflictError, ForbiddenError, NotFoundError
from app.core.rbac import Permission, StaffRole, has_all_permissions, has_any_role
from app.repositories.parts_reconciliation import (
    IssueItemReconciliationDetailRecord,
    IssueItemReconciliationRecord,
    JobClosureReconciliationRecord,
    ReconciliationAdjustmentRecord,
    SqlAlchemyPartsReconciliationRepository,
    TechnicianCustodySummaryRecord,
    UnresolvedPartIssueSummaryRecord,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.schemas.parts_reconciliation import (
    MAX_RECONCILIATION_QUANTITY,
    MAX_RECONCILIATION_REASON_LENGTH,
    MAX_REFERENCE_CODE_LENGTH,
    MIN_RECONCILIATION_REASON_LENGTH,
    ReconciliationDiscrepancyType,
)

logger = logging.getLogger(__name__)


def _has_control_characters(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _require_reconciliation_viewer(actor: StaffUserRecord) -> None:
    """Enforce active Manager or Technician with parts consumption & return view permissions."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active authorized staff can view parts reconciliation records.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_all_permissions(
        actor.roles,
        (Permission.PARTS_CONSUMPTION_VIEW, Permission.PARTS_RETURN_VIEW),
    ):
        raise ForbiddenError(
            "You do not have permission to view parts reconciliation records.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _require_reconciliation_adjuster(actor: StaffUserRecord) -> None:
    """Enforce active Manager with Permission.STOCK_ADJUST for discrepancy write-offs."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active Managers can record reconciliation discrepancy adjustments.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_any_role(actor.roles, (StaffRole.MANAGER,)) or not has_all_permissions(
        actor.roles,
        (Permission.STOCK_ADJUST,),
    ):
        raise ForbiddenError(
            "Only authorized Managers can record reconciliation discrepancy adjustments.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _validate_adjustment_quantity(quantity: Decimal) -> Decimal:
    if isinstance(quantity, bool) or not isinstance(quantity, Decimal) or not quantity.is_finite():
        raise BusinessRuleError(
            "Adjustment quantity must be a finite decimal greater than zero.",
            code="INVALID_ADJUSTMENT_QUANTITY",
        )
    if quantity <= Decimal("0"):
        raise BusinessRuleError(
            "Adjustment quantity must be greater than zero.",
            code="INVALID_ADJUSTMENT_QUANTITY",
        )
    if quantity > MAX_RECONCILIATION_QUANTITY:
        raise BusinessRuleError(
            f"Adjustment quantity cannot exceed {MAX_RECONCILIATION_QUANTITY}.",
            code="INVALID_ADJUSTMENT_QUANTITY",
        )
    exponent = quantity.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -3:
        raise BusinessRuleError(
            "Adjustment quantity supports at most 3 decimal places.",
            code="INVALID_ADJUSTMENT_QUANTITY",
        )
    return quantity


def _validate_reason(reason: str) -> str:
    if not isinstance(reason, str) or _has_control_characters(reason):
        raise BusinessRuleError(
            "Discrepancy reason must not contain control characters.",
            code="INVALID_DISCREPANCY_REASON",
        )
    cleaned = reason.strip()
    if len(cleaned) < MIN_RECONCILIATION_REASON_LENGTH:
        raise BusinessRuleError(
            f"Discrepancy reason must contain at least {MIN_RECONCILIATION_REASON_LENGTH} "
            "characters.",
            code="INVALID_DISCREPANCY_REASON",
        )
    if len(cleaned) > MAX_RECONCILIATION_REASON_LENGTH:
        raise BusinessRuleError(
            f"Discrepancy reason cannot exceed {MAX_RECONCILIATION_REASON_LENGTH} characters.",
            code="INVALID_DISCREPANCY_REASON",
        )
    upper = cleaned.upper()
    if upper.startswith("[REF:") or upper.startswith("[RECON:"):
        raise BusinessRuleError(
            "Discrepancy reason must not start with reserved '[REF:' or '[RECON:' prefixes.",
            code="INVALID_DISCREPANCY_REASON",
        )
    return cleaned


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


class PartsReconciliationService:
    """Service orchestrating M6-08 custody queries, discrepancy adjustments, and closure gate."""

    def __init__(
        self,
        reconciliation_repo: SqlAlchemyPartsReconciliationRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._repo = reconciliation_repo
        self._audit_repo = audit_repo

    def _resolve_viewer_technician_scope(self, actor: StaffUserRecord) -> UUID | None:
        """Return None for Managers (org-wide view) or caller's technician_id for Technicians."""
        if has_any_role(actor.roles, (StaffRole.MANAGER,)):
            return None
        profile = self._repo.get_technician_by_user_id(actor.user_id)
        if profile is None:
            raise ForbiddenError(
                "A technician profile is required to view parts reconciliation records.",
                code="TECHNICIAN_PROFILE_REQUIRED",
            )
        return profile.technician_id

    def list_reconciliation_items(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID | None = None,
        job_id: UUID | None = None,
        part_issue_id: UUID | None = None,
        part_id: UUID | None = None,
        unresolved_only: bool = False,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[IssueItemReconciliationRecord], int]:
        """List issued-item reconciliation records (own for Technician; org-wide for Manager)."""
        _require_reconciliation_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        if scoped_tech_id is not None:
            if technician_id is not None and technician_id != scoped_tech_id:
                raise ForbiddenError(
                    "Technicians may only view reconciliation records for their own issued parts.",
                    code="CROSS_TECHNICIAN_ACCESS_FORBIDDEN",
                )
            effective_tech_id: UUID | None = scoped_tech_id
        else:
            effective_tech_id = technician_id

        return self._repo.list_issue_item_reconciliations(
            technician_id=effective_tech_id,
            job_id=job_id,
            part_issue_id=part_issue_id,
            part_id=part_id,
            unresolved_only=unresolved_only,
            page=page,
            page_size=page_size,
        )

    def get_reconciliation_item_detail(
        self,
        *,
        actor: StaffUserRecord,
        issue_item_id: UUID,
    ) -> IssueItemReconciliationDetailRecord:
        """Retrieve traceable reconciliation detail for one issued line item (role-scoped)."""
        _require_reconciliation_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        detail = self._repo.get_issue_item_reconciliation_detail(
            issue_item_id,
            technician_id=scoped_tech_id,
        )
        if detail is None:
            raise NotFoundError(
                "Issued part line item not found.",
                code="ISSUE_ITEM_NOT_FOUND",
            )
        return detail

    def get_technician_custody_report(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID | None = None,
        unresolved_only: bool = True,
    ) -> list[TechnicianCustodySummaryRecord]:
        """Return technician custody report (own for Technician; org-wide for Manager)."""
        _require_reconciliation_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        if scoped_tech_id is not None:
            if technician_id is not None and technician_id != scoped_tech_id:
                raise ForbiddenError(
                    "Technicians may only view their own custody report.",
                    code="CROSS_TECHNICIAN_ACCESS_FORBIDDEN",
                )
            effective_tech_id: UUID | None = scoped_tech_id
        else:
            effective_tech_id = technician_id

        return self._repo.get_technician_custody_report(
            technician_id=effective_tech_id,
            unresolved_only=unresolved_only,
        )

    def list_unresolved_issues(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID | None = None,
        job_id: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[UnresolvedPartIssueSummaryRecord], int]:
        """Identify part_issue batches with unresolved outstanding custody (role-scoped)."""
        _require_reconciliation_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        if scoped_tech_id is not None:
            if technician_id is not None and technician_id != scoped_tech_id:
                raise ForbiddenError(
                    "Technicians may only view unresolved issues for their own custody.",
                    code="CROSS_TECHNICIAN_ACCESS_FORBIDDEN",
                )
            effective_tech_id: UUID | None = scoped_tech_id
        else:
            effective_tech_id = technician_id

        return self._repo.list_unresolved_part_issues(
            technician_id=effective_tech_id,
            job_id=job_id,
            page=page,
            page_size=page_size,
        )

    def record_discrepancy_adjustment(
        self,
        *,
        actor: StaffUserRecord,
        issue_item_id: UUID,
        adjustment_quantity: Decimal,
        discrepancy_type: ReconciliationDiscrepancyType,
        reason: str,
        reference_code: str | None = None,
        client_ip: str | None = None,
    ) -> ReconciliationAdjustmentRecord:
        """Record a Manager-authorized, auditable discrepancy adjustment (M6-08)."""
        _require_reconciliation_adjuster(actor)
        if not isinstance(discrepancy_type, ReconciliationDiscrepancyType):
            raise BusinessRuleError(
                "Discrepancy type must be LOST, DAMAGED_WRITE_OFF, or OTHER_ADJUSTMENT.",
                code="INVALID_DISCREPANCY_TYPE",
            )
        validated_qty = _validate_adjustment_quantity(adjustment_quantity)
        cleaned_reason = _validate_reason(reason)
        cleaned_ref = _validate_reference_code(reference_code)

        def _record_audit(created: ReconciliationAdjustmentRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="PART_RECONCILIATION_ADJUSTED",
                    entity_type="part_issue_item",
                    entity_id=created.issue_item_id,
                    new_values={
                        "movement_id": str(created.movement_id),
                        "movement_type": created.movement_type.value,
                        "discrepancy_type": created.discrepancy_type.value,
                        "part_issue_id": str(created.part_issue_id),
                        "job_id": str(created.job_id),
                        "part_id": str(created.part_id),
                        "technician_id": str(created.technician_id),
                        "adjusted_quantity": str(created.adjusted_quantity),
                        "total_adjusted_quantity": str(created.total_adjusted_quantity),
                        "outstanding_quantity": str(created.outstanding_quantity),
                        "is_reconciled": created.is_reconciled,
                        "reason": cleaned_reason,
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        created = self._repo.create_discrepancy_adjustment(
            manager_user_id=actor.user_id,
            manager_user_name=actor.full_name,
            issue_item_id=issue_item_id,
            adjustment_quantity=validated_qty,
            discrepancy_type=discrepancy_type,
            reason=cleaned_reason,
            reference_code=cleaned_ref,
            audit_callback=_record_audit,
        )
        logger.info(
            "Parts reconciliation discrepancy adjusted: movement_id=%s issue_item_id=%s "
            "type=%s qty=%s outstanding=%s manager_id=%s",
            created.movement_id,
            created.issue_item_id,
            created.discrepancy_type.value,
            created.adjusted_quantity,
            created.outstanding_quantity,
            actor.user_id,
        )
        return created

    def check_job_closure_reconciliation(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID,
    ) -> JobClosureReconciliationRecord:
        """Inspect whether a job's issued parts are reconciled for job closure (role-scoped)."""
        _require_reconciliation_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        result = self._repo.evaluate_job_closure_reconciliation(
            job_id,
            technician_id=scoped_tech_id,
            lock_for_closure=False,
        )
        if result is None:
            raise NotFoundError(
                "Service job not found.",
                code="SERVICE_JOB_NOT_FOUND",
            )
        return result

    def assert_job_reconciled_for_closure(
        self,
        *,
        job_id: UUID,
    ) -> JobClosureReconciliationRecord:
        """Reusable M4 job-closure gate: lock issue items & block closure if custody remains.

        Raises:
            NotFoundError (404 SERVICE_JOB_NOT_FOUND): when ``job_id`` does not exist.
            ConflictError (409 JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS): when any issued part
                for the job still has ``outstanding_quantity > 0``.
        """
        result = self._repo.evaluate_job_closure_reconciliation(
            job_id,
            technician_id=None,
            lock_for_closure=True,
        )
        if result is None:
            raise NotFoundError(
                "Service job not found.",
                code="SERVICE_JOB_NOT_FOUND",
            )
        if not result.can_close_job:
            raise ConflictError(
                result.blocking_reason
                or "Service job cannot be closed while unresolved parts custody remains.",
                code="JOB_CLOSURE_BLOCKED_UNRECONCILED_PARTS",
            )
        return result
