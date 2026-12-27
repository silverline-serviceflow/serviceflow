"""Business logic for technician availability management (M5-03 / KAN-285)."""

import logging
from datetime import date, time
from uuid import UUID

from app.core.exceptions import BusinessRuleError, ConflictError, NotFoundError
from app.repositories.availability import (
    AvailabilityRecord,
    AvailabilityRepository,
    availability_windows_overlap,
)
from app.repositories.staff_users import AuditLogRepository, StaffUserRecord
from app.repositories.technicians import TechnicianRepository

logger = logging.getLogger(__name__)


class AvailabilityService:
    """Manager-authorized operations for regular technician availability windows."""

    def __init__(
        self,
        availability_repo: AvailabilityRepository,
        technician_repo: TechnicianRepository,
        *,
        audit_repo: AuditLogRepository | None = None,
    ) -> None:
        self._availability_repo = availability_repo
        self._technician_repo = technician_repo
        self._audit_repo = audit_repo

    def _require_technician(self, technician_id: UUID) -> None:
        if self._technician_repo.get_by_id(technician_id) is None:
            raise NotFoundError("Technician profile not found.", code="TECHNICIAN_NOT_FOUND")

    def _validate_ranges(
        self,
        *,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None,
    ) -> None:
        if not (0 <= day_of_week <= 6):
            raise BusinessRuleError(
                "day_of_week must be between 0 (Monday) and 6 (Sunday).",
                code="INVALID_DAY_OF_WEEK",
            )
        if start_time >= end_time:
            raise BusinessRuleError(
                "start_time must be earlier than end_time.",
                code="INVALID_TIME_RANGE",
            )
        if effective_to is not None and effective_to < effective_from:
            raise BusinessRuleError(
                "effective_to must be on or after effective_from.",
                code="INVALID_DATE_RANGE",
            )

    def _ensure_no_overlap(
        self,
        *,
        technician_id: UUID,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None,
        exclude_availability_id: UUID | None = None,
    ) -> None:
        existing = self._availability_repo.list_for_technician(
            technician_id,
            day_of_week=day_of_week,
        )
        for item in existing:
            if exclude_availability_id is not None and (
                item.availability_id == exclude_availability_id
            ):
                continue
            if availability_windows_overlap(
                day_a=day_of_week,
                start_a=start_time,
                end_a=end_time,
                eff_from_a=effective_from,
                eff_to_a=effective_to,
                day_b=item.day_of_week,
                start_b=item.start_time,
                end_b=item.end_time,
                eff_from_b=item.effective_from,
                eff_to_b=item.effective_to,
            ):
                raise ConflictError(
                    "Availability window overlaps an existing record for this technician.",
                    code="OVERLAPPING_AVAILABILITY",
                )

    def create_availability(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID,
        day_of_week: int,
        start_time: time,
        end_time: time,
        effective_from: date,
        effective_to: date | None = None,
        client_ip: str | None = None,
    ) -> AvailabilityRecord:
        """Create a non-overlapping availability window for a valid technician."""
        self._require_technician(technician_id)
        self._validate_ranges(
            day_of_week=day_of_week,
            start_time=start_time,
            end_time=end_time,
            effective_from=effective_from,
            effective_to=effective_to,
        )
        self._ensure_no_overlap(
            technician_id=technician_id,
            day_of_week=day_of_week,
            start_time=start_time,
            end_time=end_time,
            effective_from=effective_from,
            effective_to=effective_to,
        )

        created = self._availability_repo.create(
            technician_id=technician_id,
            day_of_week=day_of_week,
            start_time=start_time,
            end_time=end_time,
            effective_from=effective_from,
            effective_to=effective_to,
        )
        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_AVAILABILITY_CREATED",
                entity_type="technician_availability",
                entity_id=created.availability_id,
                new_values={
                    "technician_id": str(technician_id),
                    "day_of_week": created.day_of_week,
                    "start_time": created.start_time.isoformat(),
                    "end_time": created.end_time.isoformat(),
                    "effective_from": created.effective_from.isoformat(),
                    "effective_to": (
                        created.effective_to.isoformat() if created.effective_to else None
                    ),
                },
                ip_address=client_ip,
            )
        return created

    def list_availability(
        self,
        technician_id: UUID,
        *,
        day_of_week: int | None = None,
        active_on: date | None = None,
    ) -> list[AvailabilityRecord]:
        """List availability windows for a technician with optional day/date filters."""
        self._require_technician(technician_id)
        if day_of_week is not None and not (0 <= day_of_week <= 6):
            raise BusinessRuleError(
                "day_of_week must be between 0 (Monday) and 6 (Sunday).",
                code="INVALID_DAY_OF_WEEK",
            )
        return self._availability_repo.list_for_technician(
            technician_id,
            day_of_week=day_of_week,
            active_on=active_on,
        )

    def get_availability(
        self,
        technician_id: UUID,
        availability_id: UUID,
    ) -> AvailabilityRecord:
        """Retrieve a single availability window belonging to the given technician."""
        self._require_technician(technician_id)
        record = self._availability_repo.get_by_id(availability_id)
        if record is None or record.technician_id != technician_id:
            raise NotFoundError(
                "Availability window not found.",
                code="AVAILABILITY_NOT_FOUND",
            )
        return record

    def update_availability(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID,
        availability_id: UUID,
        update_day_of_week: bool = False,
        day_of_week: int | None = None,
        update_start_time: bool = False,
        start_time: time | None = None,
        update_end_time: bool = False,
        end_time: time | None = None,
        update_effective_from: bool = False,
        effective_from: date | None = None,
        update_effective_to: bool = False,
        effective_to: date | None = None,
        client_ip: str | None = None,
    ) -> AvailabilityRecord:
        """Update selected fields on an availability window with overlap re-validation."""
        if not (
            update_day_of_week
            or update_start_time
            or update_end_time
            or update_effective_from
            or update_effective_to
        ):
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="EMPTY_UPDATE",
            )

        previous = self.get_availability(technician_id, availability_id)

        if update_day_of_week and day_of_week is None:
            raise BusinessRuleError("day_of_week cannot be cleared.", code="INVALID_DAY_OF_WEEK")
        if update_start_time and start_time is None:
            raise BusinessRuleError("start_time cannot be cleared.", code="INVALID_TIME_RANGE")
        if update_end_time and end_time is None:
            raise BusinessRuleError("end_time cannot be cleared.", code="INVALID_TIME_RANGE")
        if update_effective_from and effective_from is None:
            raise BusinessRuleError("effective_from cannot be cleared.", code="INVALID_DATE_RANGE")

        merged_day = (
            day_of_week
            if update_day_of_week and day_of_week is not None
            else (previous.day_of_week)
        )
        merged_start = (
            start_time if update_start_time and start_time is not None else (previous.start_time)
        )
        merged_end = end_time if update_end_time and end_time is not None else previous.end_time
        merged_from = (
            effective_from
            if update_effective_from and effective_from is not None
            else previous.effective_from
        )
        merged_to = effective_to if update_effective_to else previous.effective_to

        self._validate_ranges(
            day_of_week=merged_day,
            start_time=merged_start,
            end_time=merged_end,
            effective_from=merged_from,
            effective_to=merged_to,
        )
        self._ensure_no_overlap(
            technician_id=technician_id,
            day_of_week=merged_day,
            start_time=merged_start,
            end_time=merged_end,
            effective_from=merged_from,
            effective_to=merged_to,
            exclude_availability_id=availability_id,
        )

        updated = self._availability_repo.update(
            availability_id,
            day_of_week=merged_day,
            start_time=merged_start,
            end_time=merged_end,
            effective_from=merged_from,
            effective_to=merged_to,
        )
        if updated is None:
            raise NotFoundError(
                "Availability window not found.",
                code="AVAILABILITY_NOT_FOUND",
            )

        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_AVAILABILITY_UPDATED",
                entity_type="technician_availability",
                entity_id=availability_id,
                old_values={
                    "day_of_week": previous.day_of_week,
                    "start_time": previous.start_time.isoformat(),
                    "end_time": previous.end_time.isoformat(),
                    "effective_from": previous.effective_from.isoformat(),
                    "effective_to": (
                        previous.effective_to.isoformat() if previous.effective_to else None
                    ),
                },
                new_values={
                    "day_of_week": updated.day_of_week,
                    "start_time": updated.start_time.isoformat(),
                    "end_time": updated.end_time.isoformat(),
                    "effective_from": updated.effective_from.isoformat(),
                    "effective_to": (
                        updated.effective_to.isoformat() if updated.effective_to else None
                    ),
                },
                ip_address=client_ip,
            )
        return updated

    def delete_availability(
        self,
        *,
        actor: StaffUserRecord,
        technician_id: UUID,
        availability_id: UUID,
        client_ip: str | None = None,
    ) -> None:
        """Delete an availability window for a technician (making that window unavailable)."""
        previous = self.get_availability(technician_id, availability_id)
        deleted = self._availability_repo.delete(availability_id)
        if not deleted:
            raise NotFoundError(
                "Availability window not found.",
                code="AVAILABILITY_NOT_FOUND",
            )
        if self._audit_repo is not None:
            self._audit_repo.record(
                actor_user_id=actor.user_id,
                action_type="TECHNICIAN_AVAILABILITY_DELETED",
                entity_type="technician_availability",
                entity_id=availability_id,
                old_values={
                    "technician_id": str(technician_id),
                    "day_of_week": previous.day_of_week,
                    "start_time": previous.start_time.isoformat(),
                    "end_time": previous.end_time.isoformat(),
                    "effective_from": previous.effective_from.isoformat(),
                    "effective_to": (
                        previous.effective_to.isoformat() if previous.effective_to else None
                    ),
                },
                ip_address=client_ip,
            )

    def check_availability(
        self,
        technician_id: UUID,
        *,
        target_date: date,
        start_time: time,
        end_time: time,
    ) -> tuple[bool, list[AvailabilityRecord]]:
        """Check whether a technician's schedule covers the requested date/time window.

        Days without an active covering record are treated as unavailable.
        """
        self._require_technician(technician_id)
        if start_time >= end_time:
            raise BusinessRuleError(
                "start_time must be earlier than end_time.",
                code="INVALID_TIME_RANGE",
            )

        day_of_week = target_date.weekday()
        windows = self._availability_repo.list_for_technician(
            technician_id,
            day_of_week=day_of_week,
            active_on=target_date,
        )
        # Support contiguous back-to-back windows covering the requested interval.
        covering = [w for w in windows if w.start_time < end_time and start_time < w.end_time]
        covered_until = start_time
        for window in sorted(covering, key=lambda w: w.start_time):
            if window.start_time > covered_until:
                break
            if window.end_time > covered_until:
                covered_until = window.end_time
            if covered_until >= end_time:
                return True, covering
        return False, covering
