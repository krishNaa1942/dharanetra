"""add ambient/humidity + model version history

Revision ID: 0002_oper_ambient
Revises: 0001_baseline
Create Date: 2026-08-17

Nullable ambient_temperature/humidity columns on operational_readings: old
rows lack them; brand-new rows (simulator v2) carry them so the retraining
pipeline can build feature vectors from live data. model_versions records
every training run and whether that version was promoted to serve.

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_oper_ambient"
down_revision: Union[str, None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "operational_readings",
        sa.Column("ambient_temperature", sa.Float(), nullable=True),
    )
    op.add_column(
        "operational_readings",
        sa.Column("humidity", sa.Float(), nullable=True),
    )
    op.create_table(
        "model_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("model_version", sa.String(length=40), nullable=False),
        sa.Column("trained_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("train_rows", sa.Integer(), nullable=False),
        sa.Column("test_rows", sa.Integer(), nullable=False),
        sa.Column("demand_mae", sa.Float(), nullable=False),
        sa.Column("demand_rmse", sa.Float(), nullable=False),
        sa.Column("demand_r2", sa.Float(), nullable=False),
        sa.Column("cooling_mae", sa.Float(), nullable=False),
        sa.Column("cooling_rmse", sa.Float(), nullable=False),
        sa.Column("cooling_r2", sa.Float(), nullable=False),
        sa.Column("promoted", sa.Boolean(), nullable=False, default=False),
        sa.Column("reason", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("model_versions")
    op.drop_column("operational_readings", "humidity")
    op.drop_column("operational_readings", "ambient_temperature")