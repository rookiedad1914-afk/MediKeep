"""growth_height: growth-owned height readings (Ruling R9)

Growth charts read heights only from this table, never from vitals.height
(upstream's Vitals form rewrites a row's height with the profile height on
edit). vitals_id links the vitals row written alongside; SET NULL keeps the
growth reading if that vitals row is deleted upstream.

Revision ID: c4d2e8a1f357
Revises: 9b1c0d7e2f41
Create Date: 2026-12-14 15:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "c4d2e8a1f357"
down_revision = "9b1c0d7e2f41"
depends_on = None


def upgrade() -> None:
    op.create_table(
        "growth_height",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("measured_on", sa.Date(), nullable=False),
        sa.Column("height_cm", sa.Float(), nullable=False),
        sa.Column("vitals_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vitals_id"], ["vitals.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_growth_height_patient_id", "growth_height", ["patient_id"])


def downgrade() -> None:
    op.drop_index("ix_growth_height_patient_id", table_name="growth_height")
    op.drop_table("growth_height")
