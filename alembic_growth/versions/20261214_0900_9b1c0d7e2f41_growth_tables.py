"""growth module tables (own Alembic environment: alembic_growth)

Creates growth_profile (chart sex per patient) and growth_measurement (head
circumference). Tracked in alembic_version_growth; run after upstream's
migrations with `alembic -c alembic_growth/alembic.ini upgrade head`.

Revision ID: 9b1c0d7e2f41
Revises: (none)
Create Date: 2026-12-14 09:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

revision = "9b1c0d7e2f41"
down_revision = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "growth_profile",
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("sex", sa.String(length=1), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("sex IN ('M','F')", name="ck_growth_profile_sex"),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("patient_id"),
    )
    op.create_table(
        "growth_measurement",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("measured_on", sa.Date(), nullable=False),
        sa.Column("head_circumference_cm", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["patient_id"], ["patients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_growth_measurement_patient_id", "growth_measurement", ["patient_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_growth_measurement_patient_id", table_name="growth_measurement")
    op.drop_table("growth_measurement")
    op.drop_table("growth_profile")
