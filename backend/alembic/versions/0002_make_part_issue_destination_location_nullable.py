"""make part_issue destination_location_id nullable for single shop stock location

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-27 22:25:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | None = "0001"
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
    """Restore NOT NULL on part_issue.destination_location_id (requires no NULL rows)."""
    op.alter_column(
        "part_issue",
        "destination_location_id",
        existing_type=sa.Uuid(),
        nullable=False,
    )
