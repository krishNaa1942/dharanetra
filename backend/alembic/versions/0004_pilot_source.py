"""pilot ingestion source provenance

Revision ID: 0004_pilot_source
Revises: 0003_forecast_intervals
Create Date: 2026-08-18

Field-pilot ingestion (MVP Phase 0) needs every telemetry row to say where it
came from: simulated (twin/simulator) or metered (pilot CSV import / live
instruments). A `source` column is added to both reading tables, and the
(facility_id, timestamp, source) tuple becomes unique so the pilot CSV import
is idempotent (replaying a file skips already-imported rows).

Pre-existing rows are all simulator output, so they are stamped `simulated`
and any duplicate timestamps are collapsed before the unique index is built.

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_pilot_source"
down_revision: Union[str, None] = "0003_forecast_intervals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SOURCE_DEFAULT = "simulated"

_TABLES = ("sensor_readings", "operational_readings")


def upgrade() -> None:
    for table in _TABLES:
        op.add_column(
            table,
            sa.Column("source", sa.String(length=16), nullable=False, server_default=SOURCE_DEFAULT),
        )
        op.execute(
            f"""
            DELETE FROM {table}
            WHERE id NOT IN (
                SELECT MIN(id) FROM {table} GROUP BY facility_id, timestamp, source
            )
            """
        )
        op.create_index(
            f"uq_{table}_facility_timestamp_source",
            table,
            ["facility_id", "timestamp", "source"],
            unique=True,
        )


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.drop_index(f"uq_{table}_facility_timestamp_source", table_name=table)
        op.drop_column(table, "source")