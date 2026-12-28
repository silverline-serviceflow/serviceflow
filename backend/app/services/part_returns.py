"""Business logic for M6-07 unused, damaged, and defective parts returns."""

import logging
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.core.rbac import Permission, StaffRole, has_all_permissions, has_any_role
from app.repositories.part_returns import (
    PartIssueReturnableSummaryRecord,
    PartReturnItemDraft,
    PartReturnRecord,
    SqlAlchemyPartReturnRepository,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.schemas.part_returns import (
    MAX_REFERENCE_CODE_LENGTH,
    MAX_RETURN_ITEMS,
    MAX_RETURN_NOTE_LENGTH,
    MAX_RETURN_QUANTITY,
    PartReturnItemCondition,
)

logger = logging.getLogger(__name__)


def _has_control_characters(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _require_return_recorder(actor: StaffUserRecord) -> None:
    """Enforce active Technician with Permission.PARTS_RETURN_RECORD at the service layer."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active technicians can record parts returns.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_any_role(actor.roles, (StaffRole.TECHNICIAN,)) or not has_all_permissions(
        actor.roles,
        (Permission.PARTS_RETURN_RECORD,),
    ):
        raise ForbiddenError(
            "Only authorized technicians can record parts returns.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _require_return_viewer(actor: StaffUserRecord) -> None:
    """Enforce active Manager or Technician with Permission.PARTS_RETURN_VIEW."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active authorized staff can view parts return records.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_all_permissions(actor.roles, (Permission.PARTS_RETURN_VIEW,)):
        raise ForbiddenError(
            "You do not have permission to view parts return records.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _validate_returned_quantity(quantity: Decimal) -> Decimal:
    if isinstance(quantity, bool) or not isinstance(quantity, Decimal) or not quantity.is_finite():
        raise BusinessRuleError(
            "Returned quantity must be a finite decimal greater than zero.",
            code="INVALID_RETURNED_QUANTITY",
        )
    if quantity <= Decimal("0"):
        raise BusinessRuleError(
            "Returned quantity must be greater than zero.",
            code="INVALID_RETURNED_QUANTITY",
        )
    if quantity > MAX_RETURN_QUANTITY:
        raise BusinessRuleError(
            f"Returned quantity cannot exceed {MAX_RETURN_QUANTITY}.",
            code="INVALID_RETURNED_QUANTITY",
        )
    exponent = quantity.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -3:
        raise BusinessRuleError(
            "Returned quantity supports at most 3 decimal places.",
            code="INVALID_RETURNED_QUANTITY",
        )
    return quantity


def _validate_header_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str) or _has_control_characters(notes):
        raise BusinessRuleError(
            "Return notes must not contain control characters.",
            code="INVALID_RETURN_NOTES",
        )
    cleaned = notes.strip()
    if len(cleaned) > MAX_RETURN_NOTE_LENGTH:
        raise BusinessRuleError(
            f"Return notes cannot exceed {MAX_RETURN_NOTE_LENGTH} characters.",
            code="INVALID_RETURN_NOTES",
        )
    if cleaned.upper().startswith("[REF:"):
        raise BusinessRuleError(
            "Return notes must not start with the reserved '[REF:' prefix.",
            code="INVALID_RETURN_NOTES",
        )
    return cleaned or None


def _validate_item_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str) or _has_control_characters(notes):
        raise BusinessRuleError(
            "Return item notes must not contain control characters.",
            code="INVALID_RETURN_NOTES",
        )
    cleaned = notes.strip()
    if len(cleaned) > MAX_RETURN_NOTE_LENGTH:
        raise BusinessRuleError(
            f"Return item notes cannot exceed {MAX_RETURN_NOTE_LENGTH} characters.",
            code="INVALID_RETURN_NOTES",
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


class PartReturnService:
    """Service orchestrating technician parts returns and role-scoped retrieval."""

    def __init__(
        self,
        return_repo: SqlAlchemyPartReturnRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._return_repo = return_repo
        self._audit_repo = audit_repo

    def _resolve_viewer_technician_scope(self, actor: StaffUserRecord) -> UUID | None:
        """Return None for Managers (org-wide view) or caller's technician_id for Technicians."""
        if has_any_role(actor.roles, (StaffRole.MANAGER,)):
            return None
        profile = self._return_repo.get_technician_by_user_id(actor.user_id)
        if profile is None:
            raise ForbiddenError(
                "A technician profile is required to view parts return records.",
                code="TECHNICIAN_PROFILE_REQUIRED",
            )
        return profile.technician_id

    def record_return(
        self,
        *,
        actor: StaffUserRecord,
        part_issue_id: UUID,
        items: Sequence[PartReturnItemDraft],
        received_by_user_id: UUID | None = None,
        notes: str | None = None,
        reference_code: str | None = None,
        client_ip: str | None = None,
    ) -> PartReturnRecord:
        """Atomically record unused/damaged/defective returned parts for an issue batch."""
        _require_return_recorder(actor)
        if not items:
            raise BusinessRuleError(
                "At least one return item is required.",
                code="EMPTY_RETURN_ITEMS",
            )
        if len(items) > MAX_RETURN_ITEMS:
            raise BusinessRuleError(
                f"A single return cannot contain more than {MAX_RETURN_ITEMS} items.",
                code="TOO_MANY_RETURN_ITEMS",
            )

        cleaned_notes = _validate_header_notes(notes)
        cleaned_ref = _validate_reference_code(reference_code)

        validated_drafts: list[PartReturnItemDraft] = []
        seen_pairs: set[tuple[UUID, PartReturnItemCondition]] = set()
        for item in items:
            if not isinstance(item.item_condition, PartReturnItemCondition):
                raise BusinessRuleError(
                    "Item condition must be GOOD, DAMAGED, or DEFECTIVE.",
                    code="INVALID_ITEM_CONDITION",
                )
            pair = (item.issue_item_id, item.item_condition)
            if pair in seen_pairs:
                raise BusinessRuleError(
                    "Duplicate (issue_item_id, item_condition) entries are not allowed "
                    "within the same return.",
                    code="DUPLICATE_RETURN_ITEM_CONDITION",
                )
            seen_pairs.add(pair)
            validated_drafts.append(
                PartReturnItemDraft(
                    issue_item_id=item.issue_item_id,
                    returned_quantity=_validate_returned_quantity(item.returned_quantity),
                    item_condition=item.item_condition,
                    notes=_validate_item_notes(item.notes),
                )
            )

        def _record_audit(created: PartReturnRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="PART_RETURNED",
                    entity_type="part_return",
                    entity_id=created.part_return_id,
                    new_values={
                        "part_issue_id": str(created.part_issue_id),
                        "part_request_id": str(created.part_request_id),
                        "job_id": str(created.job_id),
                        "returned_by_technician_id": str(created.returned_by_technician_id),
                        "received_by_user_id": str(created.received_by_user_id),
                        "items": [
                            {
                                "return_item_id": str(it.return_item_id),
                                "issue_item_id": str(it.issue_item_id),
                                "part_id": str(it.part_id),
                                "returned_quantity": str(it.returned_quantity),
                                "item_condition": it.item_condition.value,
                                "restocked_to_shop": it.restocked_to_shop,
                                "movement_type": it.movement_type.value
                                if it.movement_type
                                else None,
                                "movement_id": str(it.movement_id) if it.movement_id else None,
                                "shop_balance_after": (
                                    str(it.shop_balance_after)
                                    if it.shop_balance_after is not None
                                    else None
                                ),
                                "outstanding_quantity": str(it.outstanding_quantity),
                            }
                            for it in created.items
                        ],
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        created = self._return_repo.create(
            technician_user_id=actor.user_id,
            part_issue_id=part_issue_id,
            items=validated_drafts,
            received_by_user_id=received_by_user_id,
            notes=cleaned_notes,
            reference_code=cleaned_ref,
            audit_callback=_record_audit,
        )
        logger.info(
            "Parts return recorded: part_return_id=%s part_issue_id=%s tech_id=%s items=%d",
            created.part_return_id,
            created.part_issue_id,
            created.returned_by_technician_id,
            len(created.items),
        )
        return created

    def list_returns(
        self,
        *,
        actor: StaffUserRecord,
        part_issue_id: UUID | None = None,
        issue_item_id: UUID | None = None,
        job_id: UUID | None = None,
        technician_id: UUID | None = None,
        item_condition: PartReturnItemCondition | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartReturnRecord], int]:
        """List return history (own records for Technicians, org-wide for Managers)."""
        _require_return_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        if scoped_tech_id is not None:
            if technician_id is not None and technician_id != scoped_tech_id:
                raise ForbiddenError(
                    "Technicians may only view return records for their own issued parts.",
                    code="CROSS_TECHNICIAN_ACCESS_FORBIDDEN",
                )
            effective_tech_id: UUID | None = scoped_tech_id
        else:
            effective_tech_id = technician_id

        return self._return_repo.list_returns(
            technician_id=effective_tech_id,
            part_issue_id=part_issue_id,
            issue_item_id=issue_item_id,
            job_id=job_id,
            item_condition=item_condition,
            page=page,
            page_size=page_size,
        )

    def get_return(
        self,
        *,
        actor: StaffUserRecord,
        part_return_id: UUID,
    ) -> PartReturnRecord:
        """Retrieve a return record (own for Technicians, org-wide for Managers)."""
        _require_return_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        record = self._return_repo.get_by_id(
            part_return_id,
            technician_id=scoped_tech_id,
        )
        if record is None:
            raise NotFoundError(
                "Parts return record not found.",
                code="PART_RETURN_NOT_FOUND",
            )
        return record

    def get_issue_returnable_summary(
        self,
        *,
        actor: StaffUserRecord,
        part_issue_id: UUID,
    ) -> PartIssueReturnableSummaryRecord:
        """Retrieve return eligibility and per-item outstanding breakdown (role-scoped)."""
        _require_return_viewer(actor)
        scoped_tech_id = self._resolve_viewer_technician_scope(actor)
        summary = self._return_repo.get_issue_returnable_summary(
            part_issue_id,
            technician_id=scoped_tech_id,
        )
        if summary is None:
            raise NotFoundError(
                "Parts issue record not found.",
                code="PART_ISSUE_NOT_FOUND",
            )
        return summary
