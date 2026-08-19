import enum
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DecisionType(str, enum.Enum):
    REUSE = "REUSE"
    RO = "RO"
    ZLD = "ZLD"
    BLOCK = "BLOCK"


class EventType(str, enum.Enum):
    FRESHWATER_INTAKE = "FRESHWATER_INTAKE"
    STP_WATER_RECEIVED = "STP_WATER_RECEIVED"
    BLOWDOWN = "BLOWDOWN"
    WATER_REUSED = "WATER_REUSED"
    RO_TREATMENT = "RO_TREATMENT"
    ZLD = "ZLD"
    DISCHARGE = "DISCHARGE"


class EventStatus(str, enum.Enum):
    COMPLETED = "COMPLETED"
    PENDING = "PENDING"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class Facility(Base):
    __tablename__ = "facilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    location: Mapped[str] = mapped_column(String(120))
    cooling_capacity_mw: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    sensor_readings: Mapped[list["SensorReading"]] = relationship(back_populates="facility")
    operational_readings: Mapped[list["OperationalReading"]] = relationship(back_populates="facility")
    forecasts: Mapped[list["Forecast"]] = relationship(back_populates="facility")
    decisions: Mapped[list["Decision"]] = relationship(back_populates="facility")
    water_events: Mapped[list["WaterEvent"]] = relationship(back_populates="facility")


class SensorReading(Base):
    __tablename__ = "sensor_readings"
    __table_args__ = (
        Index("ix_sensor_readings_facility_timestamp", "facility_id", "timestamp"),
        Index(
            "uq_sensor_readings_facility_timestamp_source",
            "facility_id",
            "timestamp",
            "source",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16), default="simulated")
    ph: Mapped[float] = mapped_column(Float)
    tds: Mapped[float] = mapped_column(Float)
    orp: Mapped[float] = mapped_column(Float)
    conductivity: Mapped[float] = mapped_column(Float)
    temperature: Mapped[float] = mapped_column(Float)
    flow_rate: Mapped[float] = mapped_column(Float)
    blowdown_rate: Mapped[float] = mapped_column(Float)
    calcium_hardness_mgl: Mapped[float | None] = mapped_column(Float, nullable=True)
    alkalinity_mgl: Mapped[float | None] = mapped_column(Float, nullable=True)

    facility: Mapped[Facility] = relationship(back_populates="sensor_readings")


class OperationalReading(Base):
    __tablename__ = "operational_readings"
    __table_args__ = (
        Index("ix_operational_readings_facility_timestamp", "facility_id", "timestamp"),
        Index(
            "uq_operational_readings_facility_timestamp_source",
            "facility_id",
            "timestamp",
            "source",
            unique=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(16), default="simulated")
    server_load: Mapped[float] = mapped_column(Float)
    cooling_load: Mapped[float] = mapped_column(Float)
    water_demand: Mapped[float] = mapped_column(Float)
    freshwater_intake: Mapped[float] = mapped_column(Float)
    stp_water_available: Mapped[float] = mapped_column(Float)
    ambient_temperature: Mapped[float | None] = mapped_column(Float, nullable=True)
    humidity: Mapped[float | None] = mapped_column(Float, nullable=True)

    facility: Mapped[Facility] = relationship(back_populates="operational_readings")


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_version: Mapped[str] = mapped_column(String(40))
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    train_rows: Mapped[int] = mapped_column(Integer)
    test_rows: Mapped[int] = mapped_column(Integer)
    demand_mae: Mapped[float] = mapped_column(Float)
    demand_rmse: Mapped[float] = mapped_column(Float)
    demand_r2: Mapped[float] = mapped_column(Float)
    cooling_mae: Mapped[float] = mapped_column(Float)
    cooling_rmse: Mapped[float] = mapped_column(Float)
    cooling_r2: Mapped[float] = mapped_column(Float)
    promoted: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class Forecast(Base):
    __tablename__ = "forecasts"
    __table_args__ = (Index("ix_forecasts_facility_timestamp", "facility_id", "timestamp"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    forecast_horizon_minutes: Mapped[int] = mapped_column(Integer)
    predicted_cooling_load: Mapped[float] = mapped_column(Float)
    predicted_water_demand: Mapped[float] = mapped_column(Float)
    predicted_water_demand_low: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_water_demand_high: Mapped[float | None] = mapped_column(Float, nullable=True)
    predicted_blowdown: Mapped[float] = mapped_column(Float)
    model_version: Mapped[str] = mapped_column(String(40))

    facility: Mapped[Facility] = relationship(back_populates="forecasts")


class Decision(Base):
    __tablename__ = "decisions"
    __table_args__ = (Index("ix_decisions_facility_timestamp", "facility_id", "timestamp"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True, index=True)
    water_quality_score: Mapped[float] = mapped_column(Float)
    decision: Mapped[DecisionType] = mapped_column(
        Enum(DecisionType, native_enum=False, length=16), default=DecisionType.REUSE
    )
    reason: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)

    facility: Mapped[Facility] = relationship(back_populates="decisions")


class WaterEvent(Base):
    __tablename__ = "water_events"
    __table_args__ = (Index("ix_water_events_facility_timestamp", "facility_id", "timestamp"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"))
    event_type: Mapped[EventType] = mapped_column(
        Enum(EventType, native_enum=False, length=32), index=True
    )
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    volume: Mapped[float | None] = mapped_column(Float, nullable=True)
    status: Mapped[EventStatus] = mapped_column(
        Enum(EventStatus, native_enum=False, length=16), default=EventStatus.COMPLETED
    )

    facility: Mapped[Facility] = relationship(back_populates="water_events")


class SimulatorControl(Base):
    __tablename__ = "simulator_control"

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), unique=True, index=True)
    scenario: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    facility: Mapped[Facility] = relationship()


class TwinCalibration(Base):
    """Per-facility twin parameters (MVP Phase 1).

    A row is created the first time a facility's calibration is read or
    written; values mirror TwinParameters defaults until calibrated.
    ``tau_minutes`` is an explicit time-constant override for the TDS
    relaxation (the fitted value from `twin_calibration.fit_tds_tau`);
    when set it replaces the physical volume / (blowdown + drift) tau.
    """

    __tablename__ = "twin_calibrations"

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), unique=True, index=True)
    makeup_tds_ppm: Mapped[float] = mapped_column(Float)
    recirculation_lpm_per_mw: Mapped[float] = mapped_column(Float)
    evaporation_fraction: Mapped[float] = mapped_column(Float)
    drift_fraction: Mapped[float] = mapped_column(Float)
    system_volume_l_per_mw: Mapped[float] = mapped_column(Float)
    max_cycles: Mapped[float] = mapped_column(Float)
    zld_processing_lpm_per_mw: Mapped[float] = mapped_column(Float)
    tds_tolerance_pct: Mapped[float] = mapped_column(Float)
    rising_slope_ppm_per_min: Mapped[float] = mapped_column(Float)
    tau_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    facility: Mapped[Facility] = relationship()