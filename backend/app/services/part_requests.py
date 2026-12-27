"""Business logic for M6-03 technician parts request creation and ownership-scoped retrieval."""

import logging
from collections.abc import Sequence
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ForbiddenError, NotFoundError
from app.core.rbac import Permission, StaffRole, has_all_permissions, has_any_role
from app.repositories.part_requests import (
    PartRequestItemDraft,
    PartRequestRecord,
    SqlAlchemyPartRequestRepository,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.schemas.part_requests import (
    MAX_ITEM_NOTE_LENGTH,
    MAX_REQUEST_ITEMS,
    MAX_REQUEST_QUANTITY,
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
