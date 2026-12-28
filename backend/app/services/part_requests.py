"""Business logic for M6-03 technician parts request creation and ownership-scoped retrieval."""

import logging
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.core.rbac import Permission, StaffRole, has_all_permissions, has_any_role
from app.repositories.part_requests import (
    PartRequestItemDecisionDraft,
    PartRequestItemDraft,
    PartRequestRecord,
    SqlAlchemyPartRequestRepository,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.schemas.part_requests import (
    MAX_ITEM_NOTE_LENGTH,
    MAX_REQUEST_ITEMS,
    MAX_REQUEST_QUANTITY,
    MAX_REVIEW_NOTE_LENGTH,
    PartRequestItemDecision,
    PartRequestStatus,
)

logger = logging.getLogger(__name__)


def _has_control_characters(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def _require_technician_requester(actor: StaffUserRecord) -> None:
    """Enforce active Technician role + PARTS_REQUEST_CREATE permission at the service layer."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active technicians can access parts request endpoints.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_any_role(actor.roles, (StaffRole.TECHNICIAN,)) or not has_all_permissions(
        actor.roles,
        (Permission.PARTS_REQUEST_CREATE,),
    ):
        raise ForbiddenError(
            "Only authorized technicians can create or retrieve their own parts requests.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _require_parts_approver(actor: StaffUserRecord) -> None:
    """Enforce active Manager with Permission.PARTS_APPROVE at the service layer (M6-04)."""
    if not actor.is_active:
        raise ForbiddenError(
            "Only active managers can review parts requests.",
            code="ACCOUNT_INACTIVE",
        )
    if not has_all_permissions(actor.roles, (Permission.PARTS_APPROVE,)):
        raise ForbiddenError(
            "Only authorized managers can view or review parts requests.",
            code="INSUFFICIENT_PERMISSIONS",
        )


def _validate_quantity(quantity: Decimal) -> Decimal:
    """Validate positive quantity precision consistently across API and direct service calls."""
    if not isinstance(quantity, Decimal) or not quantity.is_finite():
        raise BusinessRuleError(
            "Requested quantity must be a finite decimal greater than zero.",
            code="INVALID_REQUESTED_QUANTITY",
        )
    if quantity <= Decimal("0"):
        raise BusinessRuleError(
            "Requested quantity must be greater than zero.",
            code="INVALID_REQUESTED_QUANTITY",
        )
    if quantity > MAX_REQUEST_QUANTITY:
        raise BusinessRuleError(
            f"Requested quantity cannot exceed {MAX_REQUEST_QUANTITY}.",
            code="INVALID_REQUESTED_QUANTITY",
        )
    exponent = quantity.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -3:
        raise BusinessRuleError(
            "Requested quantity supports at most 3 decimal places.",
            code="INVALID_REQUESTED_QUANTITY",
        )
    return quantity


def _validate_item_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str) or _has_control_characters(notes):
        raise BusinessRuleError(
            "Item notes must not contain control characters.",
            code="INVALID_ITEM_NOTES",
        )
    cleaned = notes.strip()
    if len(cleaned) > MAX_ITEM_NOTE_LENGTH:
        raise BusinessRuleError(
            f"Item notes cannot exceed {MAX_ITEM_NOTE_LENGTH} characters.",
            code="INVALID_ITEM_NOTES",
        )
    return cleaned or None


def _validate_approved_quantity(
    decision: PartRequestItemDecision,
    approved_quantity: Decimal | None,
) -> Decimal:
    """Validate approved_quantity precision and decision alignment without silent rounding."""
    if decision is PartRequestItemDecision.REJECT:
        if approved_quantity is None:
            return Decimal("0.000")
        if (
            isinstance(approved_quantity, bool)
            or not isinstance(approved_quantity, Decimal)
            or not approved_quantity.is_finite()
        ):
            raise BusinessRuleError(
                "Approved quantity must be a finite decimal.",
                code="INVALID_APPROVED_QUANTITY",
            )
        exponent = approved_quantity.as_tuple().exponent
        if isinstance(exponent, int) and exponent < -3:
            raise BusinessRuleError(
                "Approved quantity supports at most 3 decimal places.",
                code="INVALID_APPROVED_QUANTITY",
            )
        if approved_quantity != Decimal("0"):
            raise BusinessRuleError(
                "Approved quantity must be zero when rejecting an item.",
                code="INVALID_APPROVED_QUANTITY",
            )
        return Decimal("0.000")

    if (
        approved_quantity is None
        or isinstance(approved_quantity, bool)
        or not isinstance(approved_quantity, Decimal)
        or not approved_quantity.is_finite()
    ):
        raise BusinessRuleError(
            "Approved quantity must be a finite decimal greater than zero when approving.",
            code="INVALID_APPROVED_QUANTITY",
        )
    if approved_quantity <= Decimal("0"):
        raise BusinessRuleError(
            "Approved quantity must be greater than zero when approving.",
            code="INVALID_APPROVED_QUANTITY",
        )
    if approved_quantity > MAX_REQUEST_QUANTITY:
        raise BusinessRuleError(
            f"Approved quantity cannot exceed {MAX_REQUEST_QUANTITY}.",
            code="INVALID_APPROVED_QUANTITY",
        )
    exponent = approved_quantity.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -3:
        raise BusinessRuleError(
            "Approved quantity supports at most 3 decimal places.",
            code="INVALID_APPROVED_QUANTITY",
        )
    return approved_quantity


def _validate_review_note(review_note: str | None) -> str | None:
    if review_note is None:
        return None
    if not isinstance(review_note, str) or _has_control_characters(review_note):
        raise BusinessRuleError(
            "Review note must not contain control characters.",
            code="INVALID_REVIEW_NOTE",
        )
    cleaned = review_note.strip()
    if len(cleaned) > MAX_REVIEW_NOTE_LENGTH:
        raise BusinessRuleError(
            f"Review note cannot exceed {MAX_REVIEW_NOTE_LENGTH} characters.",
            code="INVALID_REVIEW_NOTE",
        )
    return cleaned or None


class PartRequestService:
    """Service orchestrating technician parts request creation and ownership-scoped retrieval."""

    def __init__(
        self,
        request_repo: SqlAlchemyPartRequestRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._request_repo = request_repo
        self._audit_repo = audit_repo

    def create_part_request(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID,
        items: Sequence[PartRequestItemDraft],
        client_ip: str | None = None,
    ) -> PartRequestRecord:
        """Create a PENDING parts request for an assigned eligible job without modifying stock."""
        _require_technician_requester(actor)

        if not items:
            raise BusinessRuleError(
                "A parts request must contain at least one item.",
                code="EMPTY_PART_REQUEST_ITEMS",
            )
        if len(items) > MAX_REQUEST_ITEMS:
            raise BusinessRuleError(
                f"A parts request cannot contain more than {MAX_REQUEST_ITEMS} items.",
                code="TOO_MANY_PART_REQUEST_ITEMS",
            )

        validated_drafts: list[PartRequestItemDraft] = []
        seen_part_ids: set[UUID] = set()
        for item in items:
            if item.part_id in seen_part_ids:
                raise BusinessRuleError(
                    "Duplicate part_id entries are not allowed within the same parts request.",
                    code="DUPLICATE_PART_IN_REQUEST",
                )
            seen_part_ids.add(item.part_id)
            validated_qty = _validate_quantity(item.requested_quantity)
            validated_notes = _validate_item_notes(item.notes)
            validated_drafts.append(
                PartRequestItemDraft(
                    part_id=item.part_id,
                    requested_quantity=validated_qty,
                    notes=validated_notes,
                )
            )

        def _record_audit(created: PartRequestRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="PART_REQUEST_CREATED",
                    entity_type="part_request",
                    entity_id=created.part_request_id,
                    new_values={
                        "job_id": str(created.job_id),
                        "requested_by_technician_id": str(created.requested_by_technician_id),
                        "request_status": created.request_status.value,
                        "item_count": len(created.items),
                        "items": [
                            {
                                "part_id": str(entry.part_id),
                                "requested_quantity": str(entry.requested_quantity),
                            }
                            for entry in created.items
                        ],
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        created = self._request_repo.create(
            technician_user_id=actor.user_id,
            job_id=job_id,
            items=validated_drafts,
            audit_callback=_record_audit,
        )
        logger.info(
            "Parts request created: part_request_id=%s job_id=%s technician_id=%s items=%d",
            created.part_request_id,
            created.job_id,
            created.requested_by_technician_id,
            len(created.items),
        )
        return created

    def list_own_part_requests(
        self,
        *,
        actor: StaffUserRecord,
        job_id: UUID | None = None,
        request_status: PartRequestStatus | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartRequestRecord], int]:
        """List paginated parts requests owned strictly by the authenticated technician."""
        _require_technician_requester(actor)
        profile = self._request_repo.get_technician_by_user_id(actor.user_id)
        if profile is None:
            raise ForbiddenError(
                "A technician profile is required to access parts requests.",
                code="TECHNICIAN_PROFILE_REQUIRED",
            )
        return self._request_repo.list_for_technician(
            technician_id=profile.technician_id,
            job_id=job_id,
            request_status=request_status,
            page=page,
            page_size=page_size,
        )

    def get_own_part_request(
        self,
        *,
        actor: StaffUserRecord,
        part_request_id: UUID,
    ) -> PartRequestRecord:
        """Retrieve a single parts request owned by the authenticated technician.

        Returns 404 Not Found for both missing requests and requests owned by another
        technician to prevent IDOR enumeration.
        """
        _require_technician_requester(actor)
        profile = self._request_repo.get_technician_by_user_id(actor.user_id)
        if profile is None:
            raise ForbiddenError(
                "A technician profile is required to access parts requests.",
                code="TECHNICIAN_PROFILE_REQUIRED",
            )
        record = self._request_repo.get_for_technician(
            part_request_id=part_request_id,
            technician_id=profile.technician_id,
        )
        if record is None:
            raise NotFoundError(
                "Parts request not found.",
                code="PART_REQUEST_NOT_FOUND",
            )
        return record

    def list_part_requests_for_review(
        self,
        *,
        actor: StaffUserRecord,
        request_status: PartRequestStatus | None = None,
        job_id: UUID | None = None,
        technician_id: UUID | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[PartRequestRecord], int]:
        """List paginated parts requests for Manager review (M6-04)."""
        _require_parts_approver(actor)
        return self._request_repo.list_for_review(
            request_status=request_status,
            job_id=job_id,
            technician_id=technician_id,
            page=page,
            page_size=page_size,
        )

    def get_part_request_for_review(
        self,
        *,
        actor: StaffUserRecord,
        part_request_id: UUID,
    ) -> PartRequestRecord:
        """Retrieve complete parts request detail for Manager review (M6-04)."""
        _require_parts_approver(actor)
        record = self._request_repo.get_by_id(part_request_id)
        if record is None:
            raise NotFoundError(
                "Parts request not found.",
                code="PART_REQUEST_NOT_FOUND",
            )
        return record

    def review_part_request(
        self,
        *,
        actor: StaffUserRecord,
        part_request_id: UUID,
        decisions: Sequence[PartRequestItemDecisionDraft],
        review_note: str | None = None,
        client_ip: str | None = None,
    ) -> PartRequestRecord:
        """Apply Manager item-level approve/reject decisions without mutating stock (M6-04)."""
        _require_parts_approver(actor)

        if not decisions:
            raise BusinessRuleError(
                "At least one item decision is required to review a parts request.",
                code="EMPTY_REVIEW_DECISIONS",
            )
        if len(decisions) > MAX_REQUEST_ITEMS:
            raise BusinessRuleError(
                f"A review cannot contain more than {MAX_REQUEST_ITEMS} item decisions.",
                code="TOO_MANY_REVIEW_DECISIONS",
            )

        cleaned_note = _validate_review_note(review_note)
        validated_decisions: list[PartRequestItemDecisionDraft] = []
        seen_item_ids: set[UUID] = set()
        for entry in decisions:
            if entry.request_item_id in seen_item_ids:
                raise BusinessRuleError(
                    "Duplicate request_item_id entries are not allowed within the same review.",
                    code="DUPLICATE_REQUEST_ITEM_IN_REVIEW",
                )
            seen_item_ids.add(entry.request_item_id)
            validated_qty = _validate_approved_quantity(entry.decision, entry.approved_quantity)
            validated_decisions.append(
                PartRequestItemDecisionDraft(
                    request_item_id=entry.request_item_id,
                    decision=entry.decision,
                    approved_quantity=validated_qty,
                )
            )

        def _record_audit(reviewed: PartRequestRecord) -> None:
            if self._audit_repo is not None:
                self._audit_repo.record(
                    actor_user_id=actor.user_id,
                    action_type="PART_REQUEST_REVIEWED",
                    entity_type="part_request",
                    entity_id=reviewed.part_request_id,
                    old_values={"request_status": PartRequestStatus.PENDING.value},
                    new_values={
                        "request_status": reviewed.request_status.value,
                        "reviewed_by_user_id": str(actor.user_id),
                        "reviewed_at": (
                            reviewed.reviewed_at.isoformat() if reviewed.reviewed_at else None
                        ),
                        "review_note": reviewed.review_note,
                        "items": [
                            {
                                "request_item_id": str(item.request_item_id),
                                "part_id": str(item.part_id),
                                "requested_quantity": str(item.requested_quantity),
                                "approved_quantity": str(item.approved_quantity),
                                "item_status": item.item_status.value,
                            }
                            for item in reviewed.items
                        ],
                    },
                    ip_address=client_ip,
                    commit=False,
                )

        reviewed = self._request_repo.review(
            part_request_id=part_request_id,
            reviewer_user_id=actor.user_id,
            decisions=validated_decisions,
            review_note=cleaned_note,
            audit_callback=_record_audit,
        )
        logger.info(
            "Parts request reviewed: part_request_id=%s status=%s reviewer_user_id=%s",
            reviewed.part_request_id,
            reviewed.request_status.value,
            actor.user_id,
        )
        return reviewed
