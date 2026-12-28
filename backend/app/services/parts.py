"""Business logic for parts catalogue management (M6-01)."""

from decimal import Decimal
from uuid import UUID

from app.core.exceptions import BusinessRuleError, NotFoundError
from app.repositories.parts import PartRecord, SqlAlchemyPartRepository


class PartsService:
    """Business operations for maintaining the parts catalogue."""

    def __init__(self, part_repo: SqlAlchemyPartRepository) -> None:
        self._part_repo = part_repo

    def create_part(
        self,
        *,
        sku: str,
        part_name: str,
        unit_of_measure: str,
        reorder_level: Decimal,
        description: str | None = None,
    ) -> PartRecord:
        """Create a new catalogue part."""
        return self._part_repo.create(
            sku=sku,
            part_name=part_name,
            unit_of_measure=unit_of_measure,
            reorder_level=reorder_level,
            description=description,
        )

    def get_part(self, part_id: UUID) -> PartRecord:
        """Retrieve a catalogue part by ID."""
        record = self._part_repo.get_by_id(part_id)

        if record is None:
            raise NotFoundError(
                "Part does not exist.",
                code="PART_NOT_FOUND",
            )

        return record

    def update_part(
        self,
        part_id: UUID,
        values: dict,
    ) -> PartRecord:
        """Update an existing catalogue part."""
        if not values:
            raise BusinessRuleError(
                "At least one field must be provided for update.",
                code="INVALID_PART_UPDATE",
            )

        self.get_part(part_id)

        return self._part_repo.update(part_id, values)

    def list_parts(
        self,
        *,
        search: str | None = None,
        is_active: bool | None = None,
        page: int = 1,
        page_size: int = 50,
    ) -> tuple[list[PartRecord], int]:
        """Return filtered parts and their total count."""
        offset = (page - 1) * page_size

        records = self._part_repo.list_parts(
            search=search,
            is_active=is_active,
            limit=page_size,
            offset=offset,
        )

        total = self._part_repo.count_parts(
            search=search,
            is_active=is_active,
        )

        return records, total
