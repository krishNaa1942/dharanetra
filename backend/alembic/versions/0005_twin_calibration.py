"""per-facility twin calibration

Revision ID: 0005_twin_calibration
Revises: 0004_pilot_source
Create Date: 2026-08-18

MVP Phase 1: the twin's physical assumptions (recirculation per MW,
system volume, TDS time constant, ...) must be calibrated per facility
from the field pilot. A twin_calibrations row holds the per-facility
overrides plus an optional fitted tau override.

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_twin_calibration"
down_revision: Union[str, None] = "0004_pilot_source"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "twin_calibrations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=False),
        sa.Column("makeup_tds_ppm", sa.Float(), nullable=False),
        sa.Column("recirculation_lpm_per_mw", sa.Float(), nullable=False),
        sa.Column("evaporation_fraction", sa.Float(), nullable=False),
        sa.Column("drift_fraction", sa.Float(), nullable=False),
        sa.Column("system_volume_l_per_mw", sa.Float(), nullable=False),
        sa.Column("max_cycles", sa.Float(), nullable=False),
        sa.Column("zld_processing_lpm_per_mw", sa.Float(), nullable=False),
        sa.Column("tds_tolerance_pct", sa.Float(), nullable=False),
        sa.Column("rising_slope_ppm_per_min", sa.Float(), nullable=False),
        sa.Column("tau_minutes", sa.Float(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_twin_calibrations_facility_id", "twin_calibrations", ["facility_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_twin_calibrations_facility_id", table_name="twin_calibrations")
    op.drop_table("twin_calibrations")