"""Mass-balance digital twin of the cooling-water loop.

The twin is a small physical model of the loop. From the metered sides
(sensor quality points + operational readings) it derives the flows that
are not directly metered (recirculation, evaporation, drift), checks the
freshwater/makeup balance, and predicts where TDS is heading given the
current blowdown rate.

Model (all parameters are explicit assumptions, returned in the JSON):

- Recirculation R = cooling_capacity × loading (L/min)
- Evaporation   E = R × evaporation_fraction   (ΔT ≈ 7 °C)
- Drift         D = R × drift_fraction
- Blowdown      B = metered blowdown_rate
- Cycles N = (E + B + D) / (B + D), capped at max_cycles
- Equilibrium TDS = N × makeup_tds; circulating water relaxes to it
  exponentially with tau = system_volume / (B + D)

"Status" is one of INSUFFICIENT_DATA / DEGRADED / OK.
"""

import logging
from dataclasses import asdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Facility, OperationalReading, SensorReading
from app.services.twin_calibration import (
    CLOSURE_DEGRADED,
    CLOSURE_INSUFFICIENT,
    DEFAULT_CLOSURE_THRESHOLD_PCT,
    compute_closure,
    fit_tds_tau,
    get_twin_parameters,
)
from app.services.twin_model import TwinParameters

logger = logging.getLogger("dharanetra.twin")

STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_INSUFFICIENT = "INSUFFICIENT_DATA"

TDS_IN_BALANCE = "IN_BALANCE"
TDS_RISING = "RISING"
TDS_FALLING = "FALLING"
TDS_INSUFFICIENT = "INSUFFICIENT"

BALANCE_ADEQUATE = "ADEQUATE"
BALANCE_SHORTFALL = "SHORTFALL"
BALANCE_SURPLUS = "SURPLUS"

MODEL_NAME = "mass_balance_v1"
SERIES_WINDOW = 12


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _linear_slope(points: list[tuple[float, float]]) -> float | None:
    """Least-squares slope of (minutes, value) points."""
    if len(points) < 2:
        return None
    n = len(points)
    x_mean = sum(p[0] for p in points) / n
    y_mean = sum(p[1] for p in points) / n
    numerator = sum((p[0] - x_mean) * (p[1] - y_mean) for p in points)
    denominator = sum((p[0] - x_mean) ** 2 for p in points)
    return numerator / denominator if denominator > 0 else None


def _tds_state(measured: float, equilibrium: float, slope: float | None, params: TwinParameters) -> str:
    if slope is None and not (measured >= equilibrium * (1 + params.tds_tolerance_pct / 100)):
        if measured <= equilibrium * (1 - params.tds_tolerance_pct / 100):
            return TDS_FALLING
        return TDS_IN_BALANCE
    above = measured >= equilibrium * (1 + params.tds_tolerance_pct / 100)
    below = measured <= equilibrium * (1 - params.tds_tolerance_pct / 100)
    sloping_up = slope is not None and slope >= params.rising_slope_ppm_per_min
    sloping_down = slope is not None and slope <= -params.rising_slope_ppm_per_min
    if above and not sloping_down:
        return TDS_RISING
    if below and not sloping_up:
        return TDS_FALLING
    if sloping_up and measured >= equilibrium * 0.92:
        return TDS_RISING
    if sloping_down and measured <= equilibrium * 1.08:
        return TDS_FALLING
    return TDS_IN_BALANCE


def compute_twin_state(db: Session, facility_id: int) -> dict:
    now = datetime.now(timezone.utc)
    facility = db.get(Facility, facility_id)
    capacity = facility.cooling_capacity_mw if facility and facility.cooling_capacity_mw > 0 else 100.0
    params, calibration_meta = get_twin_parameters(db, facility_id)
    tau_override = calibration_meta.get("tau_minutes")
    model = {
        "name": MODEL_NAME,
        "parameters": {
            k: (round(v, 4) if isinstance(v, float) else v) for k, v in asdict(params).items()
        },
        "calibration": {
            "source": calibration_meta["source"],
            "updated_at": (
                calibration_meta["updated_at"].isoformat()
                if calibration_meta["updated_at"] is not None
                else None
            ),
            "tau_minutes_override": tau_override,
        },
    }

    sensors = list(
        db.scalars(
            select(SensorReading)
            .where(SensorReading.facility_id == facility_id)
            .order_by(SensorReading.timestamp.desc())
            .limit(SERIES_WINDOW)
        )
    )
    ops = list(
        db.scalars(
            select(OperationalReading)
            .where(OperationalReading.facility_id == facility_id)
            .order_by(OperationalReading.timestamp.desc())
            .limit(SERIES_WINDOW)
        )
    )
    if not sensors or not ops:
        return {
            "as_of": now.isoformat(),
            "status": STATUS_INSUFFICIENT,
            "model": model,
            "closure": {
                "status": CLOSURE_INSUFFICIENT,
                "error_pct": None,
                "samples": 0,
                "window_hours": None,
                "threshold_pct": DEFAULT_CLOSURE_THRESHOLD_PCT,
            },
            "cycles": None,
            "flows": None,
            "tds": {
                "measured_latest": None,
                "equilibrium": None,
                "tau_minutes": None,
                "trajectory": {str(m): None for m in params.trajectory_minutes},
                "slope_ppm_per_min": None,
                "status": TDS_INSUFFICIENT,
            },
            "tanks": {"reclaimed_buffer_pct": None, "blowdown_utilization_pct": None},
            "water_balance": None,
            "facility_scale": {"recirculation_lpm": round(params.recirculation_lpm_per_mw * capacity, 1)},
            "freshness": {"sensor_seconds": None, "ops_seconds": None},
        }

    sensors = list(reversed(sensors))
    ops = list(reversed(ops))
    latest_sensor = sensors[-1]
    latest_ops = ops[-1]
    sensor_age = max(0.0, (now - _utc(latest_sensor.timestamp)).total_seconds())
    ops_age = max(0.0, (now - _utc(latest_ops.timestamp)).total_seconds())
    stale = (
        sensor_age > params.freshness_margin_seconds
        or ops_age > params.freshness_margin_seconds
    )

    load = _clamp(latest_ops.cooling_load, 0.0, 120.0)
    recirculation = params.recirculation_lpm_per_mw * capacity * load / 100.0
    evaporation = recirculation * params.evaporation_fraction
    drift = recirculation * params.drift_fraction
    blowdown = max(0.0, latest_sensor.blowdown_rate)
    loss_total = blowdown + drift
    if loss_total > 0.05:
        cycles = _clamp((evaporation + loss_total) / loss_total, 1.0, params.max_cycles)
        tau_minutes = tau_override if tau_override else params.system_volume_l_per_mw * capacity / loss_total
    else:
        cycles = params.max_cycles
        tau_minutes = tau_override

    equilibrium = cycles * params.makeup_tds_ppm
    measured_tds = latest_sensor.tds
    slope = None
    if len(sensors) >= 3:
        start = sensors[0]
        points = [
            ((_utc(r.timestamp) - _utc(start.timestamp)).total_seconds() / 60.0, r.tds)
            for r in sensors
        ]
        span = points[-1][0] - points[0][0]
        if 1.0 <= span <= 240.0:
            slope = _linear_slope(points)

    trajectory = {}
    for minutes in params.trajectory_minutes:
        if tau_minutes is not None and tau_minutes > 0:
            value = equilibrium + (measured_tds - equilibrium) * (
                2.718281828459045 ** (-minutes / tau_minutes)
            )
            trajectory[str(minutes)] = round(value, 1)
        else:
            trajectory[str(minutes)] = None

    tank_pct = _clamp(latest_ops.stp_water_available, 0.0, 100.0)
    zld_capacity = params.zld_processing_lpm_per_mw * capacity
    blowdown_mean = sum(r.blowdown_rate for r in sensors) / len(sensors)
    blowdown_utilization = (
        round(100.0 * blowdown_mean / zld_capacity, 0) if zld_capacity > 0 else None
    )

    demand = latest_ops.water_demand
    reclaimed = demand * latest_ops.stp_water_available / 100.0
    makeup_required = demand - reclaimed
    makeup_taken = latest_ops.freshwater_intake
    uncovered = makeup_required - makeup_taken
    if uncovered > 0.05 * demand:
        balance_status = BALANCE_SHORTFALL
    elif uncovered < -0.05 * demand:
        balance_status = BALANCE_SURPLUS
    else:
        balance_status = BALANCE_ADEQUATE

    closure = compute_closure(db, facility_id, params)
    fit = fit_tds_tau(db, facility_id, params)
    if stale:
        overall_status = STATUS_DEGRADED
    elif closure["status"] == CLOSURE_DEGRADED:
        overall_status = STATUS_DEGRADED
    else:
        overall_status = STATUS_OK

    return {
        "as_of": now.isoformat(),
        "status": overall_status,
        "model": model,
        "closure": closure,
        "cycles": round(cycles, 2),
        "flows": {
            "reclaimed_lpm": round(reclaimed, 1),
            "makeup_lpm": round(makeup_required, 1),
            "evaporation_lpm": round(evaporation, 1),
            "drift_lpm": round(drift, 2),
            "blowdown_lpm": round(blowdown, 1),
        },
        "tds": {
            "measured_latest": round(measured_tds, 0),
            "equilibrium": round(equilibrium, 0),
            "tau_minutes": round(tau_minutes, 0) if tau_minutes is not None else None,
            "tau_fitted_minutes": (round(fit["tau_minutes"], 1) if fit else None),
            "trajectory": trajectory,
            "slope_ppm_per_min": round(slope, 3) if slope is not None else None,
            "status": _tds_state(measured_tds, equilibrium, slope, params),
        },
        "tanks": {
            "reclaimed_buffer_pct": round(tank_pct, 0),
            "blowdown_utilization_pct": (
                round(blowdown_utilization, 0) if blowdown_utilization is not None else None
            ),
        },
        "water_balance": {
            "demand_lpm": round(demand, 1),
            "reclaimed_supply_lpm": round(reclaimed, 1),
            "makeup_required_lpm": round(makeup_required, 1),
            "makeup_taken_lpm": round(makeup_taken, 1),
            "uncovered_lpm": round(uncovered, 1),
            "status": balance_status,
        },
        "facility_scale": {
            "recirculation_lpm": round(recirculation, 1),
            "system_volume_l": round(params.system_volume_l_per_mw * capacity, 0),
        },
        "freshness": {
            "sensor_seconds": round(sensor_age, 0),
            "ops_seconds": round(ops_age, 0),
        },
    }