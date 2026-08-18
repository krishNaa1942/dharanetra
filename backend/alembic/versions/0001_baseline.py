"""baseline schema

Revision ID: 0001_baseline
Revises:
Create Date: 2026-08-17

"""
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _event_enum() -> sa.Enum:
    return sa.Enum(
        "FRESHWATER_INTAKE",
        "STP_WATER_RECEIVED",
        "BLOWDOWN",
        "WATER_REUSED",
        "RO_TREATMENT",
        "ZLD",
        "DISCHARGE",
        name="eventtype",
        native_enum=False,
        length=32,
    )


def _decision_enum() -> sa.Enum:
    return sa.Enum(
        "REUSE", "RO", "ZLD", "BLOCK", name="decisiontype", native_enum=False, length=16
    )


def _status_enum() -> sa.Enum:
    return sa.Enum(
        "COMPLETED", "PENDING", "BLOCKED", "FAILED", name="eventstatus", native_enum=False, length=16
    )


def upgrade() -> None:
    op.create_table(
        "facilities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("location", sa.String(length=120), nullable=False),
        sa.Column("cooling_capacity_mw", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name"),
    )
    op.create_index("ix_facilities_name", "facilities", ["name"])

    op.bulk_insert(
        sa.table(
            "facilities",
            sa.column("name", sa.String(120)),
            sa.column("location", sa.String(120)),
            sa.column("cooling_capacity_mw", sa.Float()),
            sa.column("created_at", sa.DateTime(timezone=True)),
        ),
        [
            {
                "name": "DC-HYD-01",
                "location": "Hyderabad",
                "cooling_capacity_mw": 100.0,
                "created_at": datetime.now(timezone.utc),
            }
        ],
    )

    op.create_table(
        "sensor_readings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ph", sa.Float(), nullable=False),
        sa.Column("tds", sa.Float(), nullable=False),
        sa.Column("orp", sa.Float(), nullable=False),
        sa.Column("conductivity", sa.Float(), nullable=False),
        sa.Column("temperature", sa.Float(), nullable=False),
        sa.Column("flow_rate", sa.Float(), nullable=False),
        sa.Column("blowdown_rate", sa.Float(), nullable=False),
    )
    op.create_index(
        "ix_sensor_readings_facility_timestamp", "sensor_readings", ["facility_id", "timestamp"]
    )

    op.create_table(
        "operational_readings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("server_load", sa.Float(), nullable=False),
        sa.Column("cooling_load", sa.Float(), nullable=False),
        sa.Column("water_demand", sa.Float(), nullable=False),
        sa.Column("freshwater_intake", sa.Float(), nullable=False),
        sa.Column("stp_water_available", sa.Float(), nullable=False),
    )
    op.create_index(
        "ix_operational_readings_facility_timestamp",
        "operational_readings",
        ["facility_id", "timestamp"],
    )

    op.create_table(
        "forecasts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("forecast_horizon_minutes", sa.Integer(), nullable=False),
        sa.Column("predicted_cooling_load", sa.Float(), nullable=False),
        sa.Column("predicted_water_demand", sa.Float(), nullable=False),
        sa.Column("predicted_blowdown", sa.Float(), nullable=False),
        sa.Column("model_version", sa.String(length=40), nullable=False),
    )
    op.create_index(
        "ix_forecasts_facility_timestamp", "forecasts", ["facility_id", "timestamp"]
    )

    op.create_table(
        "decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("water_quality_score", sa.Float(), nullable=False),
        sa.Column("decision", _decision_enum(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
    )
    op.create_index("ix_decisions_facility_timestamp", "decisions", ["facility_id", "timestamp"])
    op.create_index("ix_decisions_request_id", "decisions", ["request_id"], unique=True)

    op.create_table(
        "water_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=False),
        sa.Column("event_type", _event_enum(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("volume", sa.Float(), nullable=True),
        sa.Column("status", _status_enum(), nullable=False),
    )
    op.create_index(
        "ix_water_events_facility_timestamp", "water_events", ["facility_id", "timestamp"]
    )
    op.create_index("ix_water_events_event_type", "water_events", ["event_type"])

    op.create_table(
        "simulator_control",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("facility_id", sa.Integer(), sa.ForeignKey("facilities.id"), nullable=False),
        sa.Column("scenario", sa.String(length=40), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("facility_id"),
    )
    op.create_index("ix_simulator_control_facility_id", "simulator_control", ["facility_id"])


def downgrade() -> None:
    op.drop_index("ix_simulator_control_facility_id", table_name="simulator_control")
    op.drop_table("simulator_control")
    op.drop_index("ix_water_events_event_type", table_name="water_events")
    op.drop_index("ix_water_events_facility_timestamp", table_name="water_events")
    op.drop_table("water_events")
    op.drop_index("ix_decisions_request_id", table_name="decisions")
    op.drop_index("ix_decisions_facility_timestamp", table_name="decisions")
    op.drop_table("decisions")
    op.drop_index("ix_forecasts_facility_timestamp", table_name="forecasts")
    op.drop_table("forecasts")
    op.drop_index("ix_operational_readings_facility_timestamp", table_name="operational_readings")
    op.drop_table("operational_readings")
    op.drop_index("ix_sensor_readings_facility_timestamp", table_name="sensor_readings")
    op.drop_table("sensor_readings")
    op.drop_index("ix_facilities_name", table_name="facilities")
    op.drop_table("facilities")
