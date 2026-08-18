import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path

import joblib
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Forecast, OperationalReading
from app.services.features import build_serve_features
from app.services.weather import fetch_current_weather

logger = logging.getLogger("dharanetra.forecast")

MODEL_DIR = (
    Path(settings.ml_model_dir)
    if settings.ml_model_dir
    else Path(__file__).resolve().parents[3] / "ml" / "models"
)
CADENCE_MINUTES = 30
BLOWDOWN_FACTOR = 0.135
WEATHER_FALLBACK_TEMPERATURE = 28.0
WEATHER_FALLBACK_HUMIDITY = 55.0

_loaded = {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None}


class ForecastUnavailable(Exception):
    pass


class NoOperationalData(Exception):
    pass


def _load_artifacts() -> dict:
    if _loaded["metadata"] is None:
        metadata_path = MODEL_DIR / "demand_metadata.json"
        if not metadata_path.exists():
            raise ForecastUnavailable(
                "Demand forecast model not found. Run `python ml/training/train_demand_model.py` first."
            )
        with metadata_path.open() as handle:
            metadata = json.load(handle)
        _loaded["metadata"] = metadata
        _loaded["models"] = {}
        if metadata.get("schema_version", 1) >= 2:
            for target, entries in metadata.get("models", {}).items():
                for minutes, quantiles in entries.items():
                    for quantile_key, filename in quantiles.items():
                        key = (target, int(minutes), quantile_key)
                        _loaded["models"][key] = joblib.load(MODEL_DIR / filename)
        else:
            _loaded["legacy_cooling"] = joblib.load(MODEL_DIR / metadata["models"]["cooling"])
            _loaded["legacy_demand"] = joblib.load(MODEL_DIR / metadata["models"]["demand"])
        logger.info(
            "Loaded demand forecast model %s (schema v%s, n_features=%d)",
            metadata["model_version"],
            metadata.get("schema_version", 1),
            len(metadata.get("features", [])),
        )
    return _loaded


def current_model_version() -> str | None:
    try:
        return _load_artifacts()["metadata"]["model_version"]
    except ForecastUnavailable:
        return None


def reset_model_cache() -> None:
    """Drop loaded artifacts so the next inference reloads from disk (post-retrain)."""
    _loaded["metadata"] = None
    _loaded["models"] = {}
    _loaded["legacy_cooling"] = None
    _loaded["legacy_demand"] = None


def is_v2() -> bool:
    try:
        return _load_artifacts()["metadata"].get("schema_version", 1) >= 2
    except ForecastUnavailable:
        return False


def _feature_vector(
    reading: OperationalReading,
    weather: dict | None,
    now: datetime,
    features: list[str],
) -> list[float]:
    temperature = (
        weather.get("temperature_2m")
        if weather and weather.get("temperature_2m") is not None
        else WEATHER_FALLBACK_TEMPERATURE
    )
    humidity = (
        weather.get("relative_humidity_2m")
        if weather and weather.get("relative_humidity_2m") is not None
        else WEATHER_FALLBACK_HUMIDITY
    )
    hour = now.hour + now.minute / 60.0
    values = {
        "hour_sin": math.sin(2.0 * math.pi * hour / 24.0),
        "hour_cos": math.cos(2.0 * math.pi * hour / 24.0),
        "day_of_week": float(now.weekday()),
        "server_load": float(reading.server_load),
        "ambient_temperature": float(temperature),
        "humidity": float(humidity),
        "cooling_load": float(reading.cooling_load),
        "water_demand": float(reading.water_demand),
    }
    return [values[name] for name in features]


def _clamp_interval(low: float, point: float, high: float) -> tuple[float, float]:
    low = min(low, point)
    high = max(high, point)
    if point > 0.0:
        low = max(low, 0.0)
    return low, high


async def generate_demand_forecast(db: Session, facility_id: int) -> dict:
    reading = db.scalars(
        select(OperationalReading)
        .where(OperationalReading.facility_id == facility_id)
        .order_by(OperationalReading.timestamp.desc(), OperationalReading.id.desc())
        .limit(1)
    ).first()
    if reading is None:
        raise NoOperationalData(
            "No operational readings for facility. Seed data first with the sensor simulator."
        )

    artifacts = _load_artifacts()
    metadata = artifacts["metadata"]
    weather = await fetch_current_weather()
    now = datetime.now(timezone.utc)

    if metadata.get("schema_version", 1) >= 2:
        return _generate_v2(db, facility_id, reading, weather, now)

    vector = [_feature_vector(reading, weather, now, metadata["features"])]
    predicted_cooling_load = float(artifacts["legacy_cooling"].predict(vector)[0])
    predicted_water_demand = float(artifacts["legacy_demand"].predict(vector)[0])
    predicted_blowdown = predicted_water_demand * BLOWDOWN_FACTOR
    forecast_row = Forecast(
        facility_id=facility_id,
        timestamp=now,
        forecast_horizon_minutes=CADENCE_MINUTES,
        predicted_cooling_load=round(predicted_cooling_load, 1),
        predicted_water_demand=round(predicted_water_demand, 1),
        predicted_blowdown=round(predicted_blowdown, 1),
        model_version=metadata["model_version"],
    )
    db.add(forecast_row)
    db.commit()
    return {
        "facility_id": facility_id,
        "as_of": now.isoformat(),
        "forecast_horizon_minutes": CADENCE_MINUTES,
        "predicted_cooling_load": round(predicted_cooling_load, 1),
        "predicted_water_demand": round(predicted_water_demand, 1),
        "predicted_blowdown": round(predicted_blowdown, 1),
        "model_version": metadata["model_version"],
        "weather_from_open_meteo": weather is not None,
        "metrics": metadata["metrics"],
        "features": dict(zip(metadata["features"], vector[0])),
        "intervals": None,
        "horizons": None,
        "feature_importance": metadata.get("feature_importance", []),
    }


def _generate_v2(
    db: Session,
    facility_id: int,
    reading: OperationalReading,
    weather: dict | None,
    now: datetime,
) -> dict:
    artifacts = _load_artifacts()
    metadata = artifacts["metadata"]
    fallback_temperature = (
        weather.get("temperature_2m")
        if weather and weather.get("temperature_2m") is not None
        else WEATHER_FALLBACK_TEMPERATURE
    )
    fallback_humidity = (
        weather.get("relative_humidity_2m")
        if weather and weather.get("relative_humidity_2m") is not None
        else WEATHER_FALLBACK_HUMIDITY
    )
    feature_values = build_serve_features(
        db,
        facility_id,
        fallback_temperature=fallback_temperature,
        fallback_humidity=fallback_humidity,
    )
    missing = [name for name in metadata["features"] if name not in feature_values]
    if missing:
        raise ForecastUnavailable(
            f"Not enough recent grid rows to build the feature vector (missing {len(missing)} features). "
            "Seeding data will resolve this."
        )
    vector = [feature_values[name] for name in metadata["features"]]

    models = artifacts["models"]
    predictions: dict = {}

    def _predict(target: str, minutes: int, quantile_key: str) -> float | None:
        estimator = models.get((target, minutes, quantile_key))
        return float(estimator.predict([vector])[0]) if estimator is not None else None

    for target in metadata["horizons"]:
        predictions[target] = {}
        for minutes in metadata["horizons"][target]:
            point = _predict(target, minutes, "q50")
            if point is None:
                continue
            width = _predict(target, minutes, "width")
            if width is not None:
                low, high = _clamp_interval(point - width, point, point + width)
            else:
                low = high = None
            predictions[target][minutes] = {
                "predicted": round(point, 1),
                "low": round(low, 1) if low is not None else None,
                "high": round(high, 1) if high is not None else None,
            }

    demand_30 = predictions["water_demand"][30]
    cooling_30 = predictions["cooling_load"][30]
    if "blowdown_rate" in predictions and 30 in predictions["blowdown_rate"]:
        predicted_blowdown = predictions["blowdown_rate"][30]["predicted"]
    else:
        predicted_blowdown = demand_30["predicted"] * BLOWDOWN_FACTOR

    forecast_row = Forecast(
        facility_id=facility_id,
        timestamp=now,
        forecast_horizon_minutes=CADENCE_MINUTES,
        predicted_cooling_load=cooling_30["predicted"],
        predicted_water_demand=demand_30["predicted"],
        predicted_blowdown=round(predicted_blowdown, 1),
        model_version=metadata["model_version"],
        predicted_water_demand_low=demand_30["low"],
        predicted_water_demand_high=demand_30["high"],
    )
    db.add(forecast_row)
    db.commit()

    return {
        "facility_id": facility_id,
        "as_of": now.isoformat(),
        "forecast_horizon_minutes": CADENCE_MINUTES,
        "predicted_cooling_load": cooling_30["predicted"],
        "predicted_water_demand": demand_30["predicted"],
        "predicted_blowdown": round(predicted_blowdown, 1),
        "model_version": metadata["model_version"],
        "weather_from_open_meteo": weather is not None,
        "metrics": metadata["metrics"],
        "features": dict(zip(metadata["features"], vector)),
        "intervals": {
            "water_demand_30": {"low": demand_30["low"], "high": demand_30["high"]},
            "cooling_load_30": {"low": cooling_30["low"], "high": cooling_30["high"]},
        },
        "horizons": [
            {
                "minutes": minutes,
                "predicted_water_demand": entry["predicted"],
                "low": entry["low"],
                "high": entry["high"],
            }
            for minutes, entry in sorted(predictions["water_demand"].items())
        ],
        "feature_importance": metadata.get("feature_importance", {}),
        "baseline_persistence": metadata.get("baseline_persistence", {}),
        "schema_version": metadata.get("schema_version", 1),
    }