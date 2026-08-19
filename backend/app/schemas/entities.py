from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import DecisionType, EventStatus, EventType

DataSource = Literal["simulated", "metered"]


class FacilityCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    location: str = Field(min_length=2, max_length=120)
    cooling_capacity_mw: float = Field(gt=0, le=10000)


class FacilityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    location: str
    cooling_capacity_mw: float
    created_at: datetime


class SensorReadingCreate(BaseModel):
    facility_id: int
    timestamp: datetime | None = None
    source: DataSource = "simulated"
    ph: float
    tds: float
    orp: float
    conductivity: float
    temperature: float
    flow_rate: float
    blowdown_rate: float
    calcium_hardness_mgl: float | None = None
    alkalinity_mgl: float | None = None


class SensorReadingOut(SensorReadingCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: datetime


class OperationalReadingCreate(BaseModel):
    facility_id: int
    timestamp: datetime | None = None
    source: DataSource = "simulated"
    server_load: float
    cooling_load: float
    water_demand: float
    freshwater_intake: float
    stp_water_available: float
    ambient_temperature: float | None = None
    humidity: float | None = None


class OperationalReadingOut(OperationalReadingCreate):
    model_config = ConfigDict(from_attributes=True)

    id: int
    timestamp: datetime


class ForecastOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    timestamp: datetime
    forecast_horizon_minutes: int
    predicted_cooling_load: float
    predicted_water_demand: float
    predicted_blowdown: float
    model_version: str


class DecisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    timestamp: datetime
    water_quality_score: float
    decision: DecisionType
    reason: str
    confidence: float


class WaterEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    facility_id: int
    event_type: EventType
    timestamp: datetime
    volume: float | None
    status: EventStatus


class WaterEventCreate(BaseModel):
    facility_id: int
    event_type: EventType
    timestamp: datetime | None = None
    volume: float | None = None
    status: EventStatus = EventStatus.COMPLETED


class SimulatorControlOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    facility_id: int
    scenario: str
    updated_at: datetime


class PilotIngestError(BaseModel):
    row: int
    message: str


class PilotIngestOut(BaseModel):
    facility_id: int
    source: DataSource
    table: Literal["sensor_readings", "operational_readings"]
    rows_total: int
    rows_inserted: int
    rows_skipped: int
    errors: list[PilotIngestError]