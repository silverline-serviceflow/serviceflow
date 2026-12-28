"""make part_issue destination_location_id nullable for single shop stock location

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-27 22:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Allow NULL destination_location_id on part_issue for single-SHOP stock issuing (M6-05)."""
    op.alter_column(
        "part_issue",
        "destination_location_id",
        existing_type=sa.Uuid(),
        nullable=True,
    )


def downgrade() -> None:
    """Restore NOT NULL on part_issue.destination_location_id when no NULL rows exist.

    Explicitly aborts before DDL if any single-SHOP issue rows have NULL
    destination_location_id so downgrading never silently loses data or leaves
    a partially modified schema.
    """
    if not op.get_context().as_sql:
        bind = op.get_bind()
        null_count = int(
            bind.execute(
                sa.text("SELECT COUNT(*) FROM part_issue WHERE destination_location_id IS NULL")
            ).scalar_one()
        )
        if null_count > 0:
            raise RuntimeError(
                f"Cannot downgrade migration 0003 to 0002: {null_count} part_issue row(s) "
                "have NULL destination_location_id. Resolve or archive those rows before "
                "restoring NOT NULL."
            )
    op.alter_column(
        "part_issue",
        "destination_location_id",
        existing_type=sa.Uuid(),
        nullable=False,
    )
