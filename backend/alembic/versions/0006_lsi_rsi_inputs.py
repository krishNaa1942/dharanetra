"""scaling/corrosion indices (LSI/RSI) inputs

Revision ID: 0006_lsi_rsi_inputs
Revises: 0005_twin_calibration
Create Date: 2026-08-18

MVP Phase 2: water-quality scoring gains Langelier/Ryznar stability
indices, which need calcium hardness and total alkalinity (as CaCO3).
Both columns are nullable: pilot panels that do not report them simply
leave the stability component out of the score.

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_lsi_rsi_inputs"
down_revision: Union[str, None] = "0005_twin_calibration"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "sensor_readings",
        sa.Column("calcium_hardness_mgl", sa.Float(), nullable=True),
    )
    op.add_column(
        "sensor_readings",
        sa.Column("alkalinity_mgl", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sensor_readings", "alkalinity_mgl")
    op.drop_column("sensor_readings", "calcium_hardness_mgl")