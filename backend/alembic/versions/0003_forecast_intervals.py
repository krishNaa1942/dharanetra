"""forecast prediction intervals

Revision ID: 0003_forecast_intervals
Revises: 0002_oper_ambient
Create Date: 2026-08-17

The v2 forecast models emit 80% prediction intervals (quantile 0.10/0.90 of the
30-minute water-demand forecast). Storing them per Forecast row lets the
verification feed and the dashboard chart draw a real per-prediction band.

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_forecast_intervals"
down_revision: Union[str, None] = "0002_oper_ambient"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "forecasts",
        sa.Column("predicted_water_demand_low", sa.Float(), nullable=True),
    )
    op.add_column(
        "forecasts",
        sa.Column("predicted_water_demand_high", sa.Float(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("forecasts", "predicted_water_demand_high")
    op.drop_column("forecasts", "predicted_water_demand_low")