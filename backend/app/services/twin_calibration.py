"""Per-facility twin calibration (MVP Phase 1).

Three pieces:

1. ``get_twin_parameters`` / ``apply_twin_parameters`` persist per-facility
   physical assumptions (recirculation per MW, system volume, TDS time
   constant, ...) in the twin_calibrations table, defaulting to the shared
   TwinParameters until the facility is calibrated.
2. ``compute_closure`` replays the twin's TDS relaxation model through the
   measured history (7-day window) and reports the mean model-vs-measured
   error. Above the closure threshold the twin reports DEGRADED: its
   parameters no longer explain the plant.
3. ``fit_tds_tau`` estimates the TDS relaxation time constant from the
   measured series (linearised exponential fit) and derives the implied
   system volume; the operator can apply the fitted tau as an override.
"""

import logging
from datetime import datetime, timedelta
from math import exp, log
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Facility, OperationalReading, SensorReading, TwinCalibration
from app.services.twin_model import CALIBRATABLE_FIELDS, PARAMS, TwinParameters

logger = logging.getLogger("dharanetra.twin_calibration")

CLOSURE_OK = "OK"
CLOSURE_DEGRADED = "DEGRADED"
CLOSURE_INSUFFICIENT = "INSUFFICIENT_DATA"
DEFAULT_CLOSURE_THRESHOLD_PCT = 10.0
CLOSURE_WINDOW_DAYS = 7.0
MAX_CLOSURE_SAMPLES = 5000


def _utc_naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None)


def get_twin_parameters(db: Session, facility_id: int) -> tuple[TwinParameters, dict]:
    row = db.scalars(
        select(TwinCalibration).where(TwinCalibration.facility_id == facility_id)
    ).first()
    if row is None:
        return PARAMS, {"source": "defaults", "updated_at": None, "tau_minutes": None}
    values = {field: getattr(row, field) for field in CALIBRATABLE_FIELDS}
    values["freshness_margin_seconds"] = settings.twin_freshness_margin_seconds
    params = TwinParameters(**values)
    meta = {
        "source": "calibrated",
        "updated_at": row.updated_at,
        "tau_minutes": row.tau_minutes,
    }
    return params, meta


def apply_twin_parameters(db: Session, facility_id: int, updates: dict) -> tuple[TwinParameters, dict]:
    row = db.scalars(
        select(TwinCalibration).where(TwinCalibration.facility_id == facility_id)
    ).first()
    if row is None:
        row = TwinCalibration(facility_id=facility_id)
        for field in CALIBRATABLE_FIELDS:
            setattr(row, field, getattr(PARAMS, field))
        db.add(row)
    for key, value in updates.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    values = {field: getattr(row, field) for field in CALIBRATABLE_FIELDS}
    values["freshness_margin_seconds"] = settings.twin_freshness_margin_seconds
    params = TwinParameters(**values)
    meta = {
        "source": "calibrated",
        "updated_at": row.updated_at,
        "tau_minutes": row.tau_minutes,
    }
    return params, meta


def _history(db: Session, facility_id: int) -> tuple[list[SensorReading], list[OperationalReading]]:
    latest = db.scalars(
        select(SensorReading.timestamp)
        .where(SensorReading.facility_id == facility_id)
        .order_by(SensorReading.timestamp.desc())
        .limit(1)
    ).first()
    if latest is None:
        return [], []
    cutoff = _utc_naive(latest) - timedelta(days=CLOSURE_WINDOW_DAYS)
    sensors = list(
        db.scalars(
            select(SensorReading)
            .where(SensorReading.facility_id == facility_id, SensorReading.timestamp >= cutoff)
            .order_by(SensorReading.timestamp.asc())
        )
    )
    ops = list(
        db.scalars(
            select(OperationalReading)
            .where(OperationalReading.facility_id == facility_id, OperationalReading.timestamp >= cutoff)
            .order_by(OperationalReading.timestamp.asc())
        )
    )
    return sensors, ops


def _paired_points(
    sensors: list[SensorReading], ops: list[OperationalReading], capacity_mw: float, params: TwinParameters
) -> list[dict]:
    """Sensor points paired with the most recent ops reading, plus twin math at each point."""
    points = []
    op_index = 0
    for sensor in sensors:
        while op_index + 1 < len(ops) and ops[op_index + 1].timestamp <= sensor.timestamp:
            op_index += 1
        op = ops[op_index] if ops else None
        load = min(120.0, max(0.0, op.cooling_load if op else 0.0))
        recirculation = params.recirculation_lpm_per_mw * capacity_mw * load / 100.0
        drift = recirculation * params.drift_fraction
        blowdown = max(0.0, sensor.blowdown_rate)
        loss = blowdown + drift
        if loss > 0.05:
            evap_share = recirculation * params.evaporation_fraction
            cycles = min(params.max_cycles, max(1.0, (evap_share + loss) / loss))
            tau_minutes = params.system_volume_l_per_mw * capacity_mw / loss
        else:
            cycles = params.max_cycles
            tau_minutes = None
        points.append(
            {
                "timestamp": sensor.timestamp,
                "measured_tds": sensor.tds,
                "equilibrium_tds": cycles * params.makeup_tds_ppm,
                "tau_minutes": tau_minutes,
                "loss_lpm": loss,
            }
        )
    return points


def compute_closure(db: Session, facility_id: int, params: TwinParameters) -> dict:
    facility = db.get(Facility, facility_id)
    capacity = facility.cooling_capacity_mw if facility and facility.cooling_capacity_mw > 0 else 100.0
    sensors, ops = _history(db, facility_id)
    if len(sensors) < 2:
        return {
            "status": CLOSURE_INSUFFICIENT,
            "error_pct": None,
            "samples": len(sensors),
            "window_hours": None,
            "threshold_pct": DEFAULT_CLOSURE_THRESHOLD_PCT,
        }
    points = _paired_points(sensors[:MAX_CLOSURE_SAMPLES], ops, capacity, params)
    if len(points) < 2:
        return {
            "status": CLOSURE_INSUFFICIENT,
            "error_pct": None,
            "samples": len(points),
            "window_hours": None,
            "threshold_pct": DEFAULT_CLOSURE_THRESHOLD_PCT,
        }

    predicted = points[0]["measured_tds"]
    errors = []
    for prev, curr in zip(points, points[1:]):
        eq = curr["equilibrium_tds"]
        tau = curr["tau_minutes"]
        dt_minutes = max(0.0, (curr["timestamp"] - prev["timestamp"]).total_seconds() / 60.0)
        if tau and tau > 0 and dt_minutes > 0:
            predicted = eq + (predicted - eq) * exp(-dt_minutes / tau)
        else:
            predicted = eq
        errors.append(abs(predicted - curr["measured_tds"]))

    mean_measured = mean(p[0]["measured_tds"] for p in zip(points, points[1:]))
    window_hours = round(
        (points[-1]["timestamp"] - points[0]["timestamp"]).total_seconds() / 3600.0, 1
    )
    if mean_measured <= 0:
        return {
            "status": CLOSURE_INSUFFICIENT,
            "error_pct": None,
            "samples": len(points),
            "window_hours": window_hours,
            "threshold_pct": DEFAULT_CLOSURE_THRESHOLD_PCT,
        }
    error_pct = 100.0 * mean(errors) / mean_measured
    return {
        "status": CLOSURE_OK if error_pct <= DEFAULT_CLOSURE_THRESHOLD_PCT else CLOSURE_DEGRADED,
        "error_pct": round(error_pct, 2),
        "samples": len(points),
        "window_hours": window_hours,
        "threshold_pct": DEFAULT_CLOSURE_THRESHOLD_PCT,
    }


def fit_tds_tau(db: Session, facility_id: int, params: TwinParameters) -> dict | None:
    """Linearised exponential fit of the TDS relaxation toward equilibrium."""
    facility = db.get(Facility, facility_id)
    capacity = facility.cooling_capacity_mw if facility and facility.cooling_capacity_mw > 0 else 100.0
    sensors, ops = _history(db, facility_id)
    if len(sensors) < 5:
        return None
    points = _paired_points(sensors[:MAX_CLOSURE_SAMPLES], ops, capacity, params)

    origin = points[0]
    origin_offset = abs(origin["measured_tds"] - origin["equilibrium_tds"])
    if origin_offset < 5.0:
        return None
    x: list[float] = []
    y: list[float] = []
    for p in points[1:]:
        offset = abs(p["measured_tds"] - p["equilibrium_tds"])
        if offset < 5.0 or p["timestamp"] <= origin["timestamp"]:
            continue
        minutes = (p["timestamp"] - origin["timestamp"]).total_seconds() / 60.0
        x.append(minutes)
        y.append(log(offset / origin_offset))
    if len(x) < 5 or x[-1] - x[0] < 60.0:
        return None

    n = len(x)
    x_mean = sum(x) / n
    y_mean = sum(y) / n
    denominator = sum((xi - x_mean) ** 2 for xi in x)
    if denominator <= 0:
        return None
    slope = sum((xi - x_mean) * (yi - y_mean) for xi, yi in zip(x, y)) / denominator
    if slope >= -1e-9:
        return None
    ss_res = sum((yi - (slope * xi + y_mean - slope * x_mean)) ** 2 for xi, yi in zip(x, y))
    ss_tot = sum((yi - y_mean) ** 2 for yi in y)
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0
    tau_minutes = -1.0 / slope
    mean_loss = mean(p["loss_lpm"] for p in points[1:])
    return {
        "tau_minutes": round(tau_minutes, 1),
        "system_volume_l": round(tau_minutes * mean_loss, 0),
        "samples": len(x),
        "r_squared": round(r_squared, 3),
    }