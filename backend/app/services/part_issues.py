"""Business logic for M6-05 Manager-authorized parts issuing from common SHOP stock."""

import logging
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.core.rbac import Permission, has_all_permissions
from app.repositories.part_issues import (
    PartIssueItemDraft,
    PartIssueRecord,
    PartRequestIssuanceSummaryRecord,
    SqlAlchemyPartIssueRepository,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.schemas.part_issues import (
    MAX_ISSUE_ITEMS,
    MAX_ISSUE_NOTE_LENGTH,
    MAX_ISSUE_QUANTITY,
    MAX_REFERENCE_CODE_LENGTH,
)

logger = logging.getLogger(__name__)


def _has_control_characters(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _require_parts_issuer(actor: StaffUserRecord) -> None:
    """Enforce active Manager with Permission.PARTS_ISSUE at the service layer."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active managers can issue parts.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_all_permissions(actor.roles, (Permission.PARTS_ISSUE,)):
        raise ForbiddenError(
            "Only authorized managers can issue parts or view issue history.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _validate_issued_quantity(quantity: Decimal) -> Decimal:
    if isinstance(quantity, bool) or not isinstance(quantity, Decimal) or not quantity.is_finite():
        raise BusinessRuleError(
            "Issued quantity must be a finite decimal greater than zero.",
            code="INVALID_ISSUED_QUANTITY",
        )
    if quantity <= Decimal("0"):
        raise BusinessRuleError(
            "Issued quantity must be greater than zero.",
            code="INVALID_ISSUED_QUANTITY",
        )
    if quantity > MAX_ISSUE_QUANTITY:
        raise BusinessRuleError(
            f"Issued quantity cannot exceed {MAX_ISSUE_QUANTITY}.",
            code="INVALID_ISSUED_QUANTITY",
        )
    exponent = quantity.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -3:
        raise BusinessRuleError(
            "Issued quantity supports at most 3 decimal places.",
            code="INVALID_ISSUED_QUANTITY",
        )
    return quantity


def _validate_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str) or _has_control_characters(notes):
        raise BusinessRuleError(
            "Issue notes must not contain control characters.",
            code="INVALID_ISSUE_NOTES",
        )
    cleaned = notes.strip()
    if len(cleaned) > MAX_ISSUE_NOTE_LENGTH:
        raise BusinessRuleError(
            f"Issue notes cannot exceed {MAX_ISSUE_NOTE_LENGTH} characters.",
            code="INVALID_ISSUE_NOTES",
        )
    if cleaned.upper().startswith("[REF:"):
        raise BusinessRuleError(
            "Issue notes must not start with the reserved '[REF:' prefix.",
            code="INVALID_ISSUE_NOTES",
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


class PartIssueService:
    """Service orchestrating Manager parts issuing from the single common SHOP location."""

    def __init__(
        self,
        issue_repo: SqlAlchemyPartIssueRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._issue_repo = issue_repo
        self._audit_repo = audit_repo

    def issue_parts(
        self,
        *,
        actor: StaffUserRecord,
        part_request_id: UUID,
        items: Sequence[PartIssueItemDraft],
        notes: str | None = None,
        reference_code: str | None = None,
        client_ip: str | None = None,
    ) -> PartIssueRecord:
        """Atomically issue approved parts from common SHOP stock with audit logging."""
        _require_parts_issuer(actor)

        if not items:
            raise BusinessRuleError(
                "At least one item is required to issue parts.",
                code="EMPTY_PART_ISSUE_ITEMS",
            )
        if len(items) > MAX_ISSUE_ITEMS:
            raise BusinessRuleError(
                f"An issue cannot contain more than {MAX_ISSUE_ITEMS} items.",
                code="TOO_MANY_PART_ISSUE_ITEMS",
            )

        cleaned_notes = _validate_notes(notes)
        cleaned_ref = _validate_reference_code(reference_code)

        validated_drafts: list[PartIssueItemDraft] = []
        seen_item_ids: set[UUID] = set()
        for entry in items:
            if entry.request_item_id in seen_item_ids:
                raise BusinessRuleError(
                    "Duplicate request_item_id entries are not allowed within the same issue.",
                    code="DUPLICATE_REQUEST_ITEM_IN_ISSUE",
                )
            seen_item_ids.add(entry.request_item_id)
            validated_qty = _validate_issued_quantity(entry.issued_quantity)
            validated_drafts.append(
                PartIssueItemDraft(
                    request_item_id=entry.request_item_id,
                    issued_quantity=validated_qty,
                )
            )

        def _record_audit(created: PartIssueRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="PART_ISSUED",
                    entity_type="part_issue",
                    entity_id=created.part_issue_id,
                    new_values={
                        "part_request_id": str(created.part_request_id),
                        "job_id": str(created.job_id),
                        "issued_to_technician_id": str(created.issued_to_technician_id),
                        "source_location_id": str(created.source_location_id),
                        "destination_location_id": None,
                        "issued_by_user_id": str(actor.user_id),
                        "items": [
                            {
                                "issue_item_id": str(item.issue_item_id),
                                "request_item_id": str(item.request_item_id),
                                "part_id": str(item.part_id),
                                "issued_quantity": str(item.issued_quantity),
                                "remaining_approved_quantity": str(
                                    item.remaining_approved_quantity
                                ),
                                "movement_id": str(item.movement_id) if item.movement_id else None,
                                "shop_balance_after": (
                                    str(item.shop_balance_after)
                                    if item.shop_balance_after is not None
                                    else None
                                ),
                            }
                            for item in created.items
                        ],
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        created = self._issue_repo.create(
            part_request_id=part_request_id,
            issued_by_user_id=actor.user_id,
            items=validated_drafts,
            notes=cleaned_notes,
            reference_code=cleaned_ref,
            audit_callback=_record_audit,
        )
        logger.info(
            "Parts issued: part_issue_id=%s part_request_id=%s items=%d actor_user_id=%s",
            created.part_issue_id,
            created.part_request_id,
            len(created.items),
            actor.user_id,
        )
        return created

    def list_part_issues(
        self,
        *,
        actor: StaffUserRecord,
        part_request_id: UUID | None = None,
        job_id: UUID | None = None,
        technician_id: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartIssueRecord], int]:
        """List paginated part issue history (Manager only)."""
        _require_parts_issuer(actor)
        return self._issue_repo.list_issues(
            part_request_id=part_request_id,
            job_id=job_id,
            technician_id=technician_id,
            page=page,
            page_size=page_size,
        )

    def get_part_issue(
        self,
        *,
        actor: StaffUserRecord,
        part_issue_id: UUID,
    ) -> PartIssueRecord:
        """Retrieve a single part issue record (Manager only)."""
        _require_parts_issuer(actor)
        record = self._issue_repo.get_by_id(part_issue_id)
        if record is None:
            raise NotFoundError(
                "Parts issue not found.",
                code="PART_ISSUE_NOT_FOUND",
            )
        return record

    def get_request_issuance_summary(
        self,
        *,
        actor: StaffUserRecord,
        part_request_id: UUID,
    ) -> PartRequestIssuanceSummaryRecord:
        """Retrieve remaining approved quantity summary for a parts request (Manager only)."""
        _require_parts_issuer(actor)
        summary = self._issue_repo.get_request_issuance_summary(part_request_id)
        if summary is None:
            raise NotFoundError(
                "Parts request not found.",
                code="PART_REQUEST_NOT_FOUND",
            )
        return summary
