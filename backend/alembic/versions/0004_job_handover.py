"""job handover

Revision ID: 0004
Revises: 0002
Create Date: 2026-12-28 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
# 0003 belongs to the open inventory pull request. Change this to "0003" if that merges first.
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_handover",
        sa.Column(
            "handover_id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False
        ),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("recorded_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("received_by_name", sa.String(length=150), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "handed_over_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('RESOLVED', 'NOT_RESOLVED')", name=op.f("ck_job_handover_outcome")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["service_job.job_id"],
            name=op.f("fk_job_handover_job_id_service_job"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["recorded_by_user_id"],
            ["app_user.user_id"],
            name=op.f("fk_job_handover_recorded_by_user_id_app_user"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("handover_id", name=op.f("pk_job_handover")),
        sa.UniqueConstraint("job_id", name=op.f("uq_job_handover_job_id")),
    )


def downgrade() -> None:
    op.drop_table("job_handover")
