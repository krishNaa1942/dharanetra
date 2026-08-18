"""Forecast verification: pair stored predictions with realized readings.

Each Forecast row carries a horizon (default 30 min). Once real operational
readings exist at `timestamp + horizon`, the prediction can be scored. The
accuracy endpoint aggregates those pairs (MAE/RMSE) and flags model drift
when live error exceeds the training-time MAE by a factor.
"""

import logging
import math
from bisect import bisect_left
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Forecast, OperationalReading
from app.services.forecast import _load_artifacts

logger = logging.getLogger("dharanetra.forecast.verification")

DRIFT_THRESHOLD = 1.5
MIN_SAMPLES = 6
MATCH_TOLERANCE_MINUTES = 5
STATUS_INSUFFICIENT = "INSUFFICIENT_DATA"
STATUS_OK = "OK"
STATUS_DRIFT = "DRIFT"
STATUS_UNMONITORED = "UNMONITORED"


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _loads_training_mae() -> dict | None:
    """Training-time MAE per target, or None if the model artifacts are absent."""
    try:
        metadata = _load_artifacts()["metadata"]
    except Exception:
        return None
    return {
        "water_demand": metadata["metrics"]["water_demand"]["mae"],
        "cooling_load": metadata["metrics"]["cooling_load"]["mae"],
    }


def forecast_accuracy(
    db: Session,
    facility_id: int,
    hours: int = 48,
    limit: int = 200,
    tolerance_minutes: int = MATCH_TOLERANCE_MINUTES,
) -> dict:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    forecasts = list(
        db.scalars(
            select(Forecast)
            .where(
                Forecast.facility_id == facility_id,
                Forecast.timestamp >= cutoff,
            )
            .order_by(Forecast.timestamp.desc())
            .limit(limit)
        )
    )
    if not forecasts:
        return {
            "verified": [],
            "summary": {
                "water_demand": _summary({}),
                "cooling_load": _summary({}),
            },
        }

    forecasts = list(reversed(forecasts))
    earliest = _utc(forecasts[0].timestamp)
    latest_target = max(_utc(f.timestamp) + timedelta(minutes=f.forecast_horizon_minutes) for f in forecasts)
    readings = list(
        db.scalars(
            select(OperationalReading)
            .where(
                OperationalReading.facility_id == facility_id,
                OperationalReading.timestamp >= earliest - timedelta(minutes=1),
                OperationalReading.timestamp <= latest_target + timedelta(minutes=tolerance_minutes),
            )
            .order_by(OperationalReading.timestamp.asc())
        )
    )

    def _nearest(ts: datetime) -> OperationalReading | None:
        target = _utc(ts)
        index = bisect_left(readings, target, key=lambda r: _utc(r.timestamp))
        candidates = []
        if index < len(readings):
            candidates.append(readings[index])
        if index > 0:
            candidates.append(readings[index - 1])
        if not candidates:
            return None
        return min(candidates, key=lambda r: abs((_utc(r.timestamp) - target).total_seconds()))

    tolerance = timedelta(minutes=tolerance_minutes)
    verified = []
    for forecast in forecasts:
        target = _utc(forecast.timestamp) + timedelta(minutes=forecast.forecast_horizon_minutes)
        reading = _nearest(target)
        if reading is None:
            continue
        if (target - _utc(reading.timestamp)).total_seconds() > tolerance.total_seconds():
            continue
        verified.append(
            {
                "as_of": _utc(forecast.timestamp).isoformat(),
                "predicted_water_demand": round(forecast.predicted_water_demand, 1),
                "actual_water_demand": round(reading.water_demand, 1),
                "error_water_demand": round(reading.water_demand - forecast.predicted_water_demand, 1),
                "predicted_water_demand_low": (
                    round(forecast.predicted_water_demand_low, 1)
                    if forecast.predicted_water_demand_low is not None
                    else None
                ),
                "predicted_water_demand_high": (
                    round(forecast.predicted_water_demand_high, 1)
                    if forecast.predicted_water_demand_high is not None
                    else None
                ),
                "predicted_cooling_load": round(forecast.predicted_cooling_load, 1),
                "actual_cooling_load": round(reading.cooling_load, 1),
                "error_cooling_load": round(reading.cooling_load - forecast.predicted_cooling_load, 1),
            }
        )

    training_mae = _loads_training_mae()

    def _summary_for(metric: str, error_key: str) -> dict:
        return _summary(
            {
                "errors": [point[error_key] for point in verified],
                "training_mae": training_mae.get(metric) if training_mae else None,
            }
        )

    return {
        "verified": verified,
        "summary": {
            "water_demand": _summary_for("water_demand", "error_water_demand"),
            "cooling_load": _summary_for("cooling_load", "error_cooling_load"),
        },
    }


def _summary(payload: dict) -> dict:
    errors = payload.get("errors", [])
    training_mae = payload.get("training_mae")
    if not errors:
        return {
            "samples": 0,
            "mae": None,
            "rmse": None,
            "training_mae": training_mae if training_mae is not None else None,
            "drift_ratio": None,
            "status": STATUS_INSUFFICIENT if training_mae is not None else STATUS_UNMONITORED,
        }
    mae = sum(abs(error) for error in errors) / len(errors)
    rmse = math.sqrt(sum(error * error for error in errors) / len(errors))
    drift_ratio = mae / training_mae if training_mae else None
    if len(errors) < MIN_SAMPLES:
        status = STATUS_INSUFFICIENT
    elif training_mae is None:
        status = STATUS_UNMONITORED
    elif drift_ratio is not None and drift_ratio > DRIFT_THRESHOLD:
        status = STATUS_DRIFT
    else:
        status = STATUS_OK
    return {
        "samples": len(errors),
        "mae": round(mae, 2),
        "rmse": round(rmse, 2),
        "training_mae": training_mae if training_mae is not None else None,
        "drift_ratio": round(drift_ratio, 2) if drift_ratio is not None else None,
        "status": status,
    }