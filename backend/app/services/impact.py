from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Facility, OperationalReading, SensorReading

BLOWDOWN_RECOVERY_RATIO = 0.65
MAX_STEP_MINUTES = 120
MIN_STEP_MINUTES = 1


class NoImpactData(Exception):
    pass


def _delta_minutes(previous: datetime, current: datetime, fallback: float) -> float:
    delta = (current - previous).total_seconds() / 60.0
    if delta < MIN_STEP_MINUTES or delta > MAX_STEP_MINUTES:
        return fallback
    return delta


def compute_impact(db: Session, facility_id: int, hours: int = 24) -> dict:
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise NoImpactData("Facility not found")

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=hours)
    operations = list(
        db.scalars(
            select(OperationalReading)
            .where(
                OperationalReading.facility_id == facility_id,
                OperationalReading.timestamp >= cutoff,
            )
            .order_by(OperationalReading.timestamp.asc())
        ).all()
    )
    if not operations:
        raise NoImpactData("No operational readings in window. Seed data first with the sensor simulator.")

    sensors = list(
        db.scalars(
            select(SensorReading)
            .where(
                SensorReading.facility_id == facility_id,
                SensorReading.timestamp >= cutoff,
            )
            .order_by(SensorReading.timestamp.asc())
        ).all()
    )
    sensor_by_timestamp = {row.timestamp: row for row in sensors}
    sensor_rows = sorted(sensor_by_timestamp.values(), key=lambda row: row.timestamp)

    step_minutes = 30.0
    previous = operations[0].timestamp
    water_volume_l = 0.0
    freshwater_volume_l = 0.0
    blowdown_volume_l = 0.0
    it_energy_kwh = 0.0
    for operation in operations:
        step = _delta_minutes(previous, operation.timestamp, step_minutes)
        previous = operation.timestamp
        step_hours = step / 60.0
        water_volume_l += operation.water_demand * step
        freshwater_volume_l += operation.freshwater_intake * step
        it_energy_kwh += (
            (operation.server_load / 100.0) * facility.cooling_capacity_mw * 1000.0 * step_hours
        )

    previous_sensor = sensor_rows[0].timestamp if sensor_rows else None
    for row in sensor_rows[1:]:
        step = _delta_minutes(previous_sensor, row.timestamp, step_minutes)
        previous_sensor = row.timestamp
        blowdown_volume_l += row.blowdown_rate * step

    reclaimed_volume_l = water_volume_l - freshwater_volume_l
    reuse_rate = reclaimed_volume_l / water_volume_l if water_volume_l else 0.0
    freshwater_reduction_pct = reuse_rate * 100.0
    recovered_blowdown_l = blowdown_volume_l * BLOWDOWN_RECOVERY_RATIO
    wue_total = water_volume_l / it_energy_kwh if it_energy_kwh else None
    wue_freshwater = freshwater_volume_l / it_energy_kwh if it_energy_kwh else None

    return {
        "facility_id": facility_id,
        "window_hours": hours,
        "as_of": now.isoformat(),
        "water_volume_l": round(water_volume_l, 1),
        "reclaimed_volume_l": round(reclaimed_volume_l, 1),
        "freshwater_volume_l": round(freshwater_volume_l, 1),
        "blowdown_volume_l": round(blowdown_volume_l, 1),
        "reuse_rate_pct": round(reuse_rate * 100.0, 1),
        "freshwater_reduction_pct": round(freshwater_reduction_pct, 1),
        "recovered_blowdown_l": round(recovered_blowdown_l, 1),
        "recovery_assumption": BLOWDOWN_RECOVERY_RATIO,
        "wue_total_l_per_kwh": round(wue_total, 4) if wue_total is not None else None,
        "wue_freshwater_l_per_kwh": round(wue_freshwater, 4) if wue_freshwater is not None else None,
        "it_energy_kwh": round(it_energy_kwh, 1),
    }