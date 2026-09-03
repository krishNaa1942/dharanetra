"""Feature engineering for the demand-forecast models.

Live readings arrive every few seconds. Raw values are noise at that cadence,
so all models (training AND serving) operate on a 5-minute grid: per-facility
mean of each telemetry column per 5-minute bucket. Targets are the *actual*
value exactly `horizon` minutes later — never a shifted raw reading — so the
training horizon (30 min) matches what verification scores against.
"""

import math
import logging
from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import OperationalReading, SensorReading

logger = logging.getLogger("dharanetra.features")

GRID_MINUTES = 5
BUCKET = timedelta(minutes=GRID_MINUTES)
MAX_GAP_FILL_BUCKETS = 6
OUTLIER_Z = 8.0
SERVE_LOOKBACK_HOURS = 24   # widened from 4h → 24h so short simulator outages don't break serving
TRAIN_WINDOW_HOURS = 168
MIN_SENSOR_COVERAGE = 0.5


def _cutoff(hours: int):
    return datetime.now(timezone.utc) - timedelta(hours=hours)

OPS_COLUMNS = [
    "server_load",
    "cooling_load",
    "water_demand",
    "freshwater_intake",
    "stp_water_available",
    "ambient_temperature",
    "humidity",
]

SENSOR_COLUMNS = ["tds", "blowdown_rate"]

HORIZONS_MINUTES: dict[str, list[int]] = {
    "water_demand": [30, 60, 120],
    "cooling_load": [30],
    "blowdown_rate": [30],
}

BASE_FEATURES = [
    "hour_sin",
    "hour_cos",
    "day_of_week",
    "facility_id",
    "server_load",
    "cooling_load",
    "water_demand",
    "demand_lag_1",
    "demand_lag_6",
    "cooling_lag_1",
    "cooling_lag_6",
    "demand_roll_mean_6",
    "demand_roll_std_6",
    "cooling_roll_mean_6",
    "demand_trend_6",
    "ambient_x_cooling",
    "ambient_temperature",
    "humidity",
]

SENSOR_FEATURES = ["tds_lag_1", "blowdown_rate_lag_1"]

DISCRETE_FEATURES = {"hour_sin", "hour_cos", "day_of_week", "facility_id"}


def target_column(target: str, minutes: int) -> str:
    return f"{target}_next_{minutes}"


def _utc_ts(ts) -> pd.Timestamp:
    value = pd.Timestamp(ts)
    if value.tzinfo is None:
        return value.tz_localize("UTC")
    return value.tz_convert("UTC")


def _facility_grid(df: pd.DataFrame) -> pd.DataFrame:
    """Sparse per-facility grid: mean of each telemetry column per 5-min bucket."""
    grid = df.assign(bucket=df["timestamp"].map(_utc_ts).dt.floor(BUCKET))
    grouped = grid.groupby("bucket")[OPS_COLUMNS].mean()
    mad = (grouped["water_demand"] - grouped["water_demand"].median()).abs().median()
    robust_z = (grouped["water_demand"] - grouped["water_demand"].median()) / (mad + 1e-9)
    return grouped.loc[robust_z.abs() <= OUTLIER_Z]


def _sensor_grid(db: Session, facility_id: int, hours: int) -> pd.DataFrame:
    cutoff = _cutoff(hours)
    rows = list(
        db.scalars(
            select(SensorReading)
            .where(
                SensorReading.facility_id == facility_id,
                SensorReading.timestamp >= cutoff,
            )
            .order_by(SensorReading.timestamp.asc())
        )
    )
    if not rows:
        return pd.DataFrame()
    frame = pd.DataFrame(
        [
            {
                "timestamp": row.timestamp,
                "tds": row.tds,
                "blowdown_rate": row.blowdown_rate,
            }
            for row in rows
        ]
    )
    frame["bucket"] = frame["timestamp"].map(_utc_ts).dt.floor(BUCKET)
    return frame.groupby("bucket")[SENSOR_COLUMNS].mean()


def _add_features(grid: pd.DataFrame, facility_id: int) -> pd.DataFrame:
    """Dense 5-min grid with lag/rolling/trend features and horizon targets.

    Targets come from the *unfilled* actuals shifted by the exact horizon
    buckets, so a target exists only when a real reading landed exactly at
    forecast-time + horizon.
    """
    index = pd.date_range(
        grid.index.min(), grid.index.max(), freq=f"{GRID_MINUTES}min", tz="UTC"
    )
    dense = grid.reindex(index)
    filled = dense[OPS_COLUMNS].ffill(limit=MAX_GAP_FILL_BUCKETS)

    out = filled.copy()
    hour = out.index.hour + out.index.minute / 60.0
    out["hour_sin"] = hour.map(lambda h: math.sin(2.0 * math.pi * h / 24.0))
    out["hour_cos"] = hour.map(lambda h: math.cos(2.0 * math.pi * h / 24.0))
    out["day_of_week"] = out.index.dayofweek.astype(float)
    out["facility_id"] = float(facility_id)

    out["demand_lag_1"] = out["water_demand"].shift(1)
    out["demand_lag_6"] = out["water_demand"].shift(6)
    out["cooling_lag_1"] = out["cooling_load"].shift(1)
    out["cooling_lag_6"] = out["cooling_load"].shift(6)
    out["demand_roll_mean_6"] = out["water_demand"].rolling(6).mean()
    out["demand_roll_std_6"] = out["water_demand"].rolling(6).std()
    out["cooling_roll_mean_6"] = out["cooling_load"].rolling(6).mean()
    out["demand_trend_6"] = out["water_demand"] - out["demand_lag_6"]
    out["ambient_x_cooling"] = out["ambient_temperature"] * out["cooling_load"]

    for target, minutes_list in HORIZONS_MINUTES.items():
        if target not in grid.columns:
            continue
        for minutes in minutes_list:
            steps = minutes // GRID_MINUTES
            out[target_column(target, minutes)] = grid[target].shift(-steps)
    return out


def _attach_sensor_features(
    features: pd.DataFrame, sensor_grid: pd.DataFrame
) -> pd.DataFrame:
    if sensor_grid.empty:
        return features.drop(columns=SENSOR_FEATURES, errors="ignore")
    sensor_dense = sensor_grid.reindex(features.index)
    sensor_filled = sensor_dense.ffill(limit=MAX_GAP_FILL_BUCKETS)
    features = features.copy()
    features["tds_lag_1"] = sensor_filled["tds"].shift(1)
    features["blowdown_rate_lag_1"] = sensor_filled["blowdown_rate"].shift(1)
    return features


def build_training_frame(
    db: Session,
    facility_id: int | None = None,
    hours: int = TRAIN_WINDOW_HOURS,
) -> tuple[pd.DataFrame, bool]:
    """Full 5-min-grid training frame for one or all facilities.

    Returns (df, sensor_ok) where sensor_ok tells callers whether TDS/blowdown
    features and the blowdown target had enough coverage to be trustworthy.
    """
    query = select(OperationalReading).where(
        OperationalReading.timestamp >= _cutoff(hours)
    )
    if facility_id is not None:
        query = query.where(OperationalReading.facility_id == facility_id)
    rows = list(db.scalars(query.order_by(OperationalReading.timestamp.asc())))
    if not rows:
        return pd.DataFrame(), False

    frame = pd.DataFrame(
        [
            {
                "timestamp": row.timestamp,
                "facility_id": row.facility_id,
                **{column: getattr(row, column) for column in OPS_COLUMNS},
            }
            for row in rows
        ]
    )

    base_frames: list[pd.DataFrame] = []
    for fid, facility_frame in frame.groupby("facility_id"):
        grid = _facility_grid(facility_frame)
        features = _add_features(grid, int(fid))
        base_frames.append(features.reset_index().rename(columns={"index": "timestamp"}))
    combined = pd.concat(base_frames).reset_index(drop=True)
    valid_rows = combined.dropna(subset=BASE_FEATURES)
    if valid_rows.empty:
        return pd.DataFrame(columns=BASE_FEATURES), False

    sensor_values = pd.DataFrame(
        index=pd.RangeIndex(len(valid_rows)), columns=SENSOR_COLUMNS, dtype=float
    )
    for fid, facility_frame in frame.groupby("facility_id"):
        sensor_grid = _sensor_grid(db, int(fid), hours)
        if sensor_grid.empty:
            continue
        mask = (valid_rows["facility_id"].to_numpy() == float(fid))
        bucket_times = pd.DatetimeIndex(valid_rows["timestamp"].to_numpy()[mask])
        sensor_values.loc[mask, SENSOR_COLUMNS] = sensor_grid.reindex(bucket_times).to_numpy()
    coverage = (
        sensor_values[SENSOR_COLUMNS].notna().mean().mean()
        if not sensor_values.empty
        else 0.0
    )
    if coverage < MIN_SENSOR_COVERAGE:
        usable = valid_rows.drop(columns=SENSOR_FEATURES, errors="ignore")
        drop_targets = [target_column("blowdown_rate", 30)]
        usable = usable.drop(columns=drop_targets, errors="ignore")
        return usable.reset_index(drop=True), False

    for name, lag_name in (("tds", "tds_lag_1"), ("blowdown_rate", "blowdown_rate_lag_1")):
        sensor_values[lag_name] = sensor_values[name].shift(1)
    usable = valid_rows.join(sensor_values[SENSOR_FEATURES])
    usable = usable.dropna(subset=BASE_FEATURES + SENSOR_FEATURES)
    return usable.reset_index(drop=True), True


def build_serve_features(
    db: Session,
    facility_id: int,
    horizons: dict[str, list[int]] | None = None,
    features: list[str] | None = None,
    fallback_temperature: float | None = None,
    fallback_humidity: float | None = None,
) -> dict[str, float]:
    """Feature values for the most recent grid row of a facility (for serving).

    Uses the same grid + feature code as training. When the latest bucket has no
    ambient weather captured, the Open-Meteo (or static) fallback fills it in.
    """
    rows = list(
        db.scalars(
            select(OperationalReading)
            .where(
                OperationalReading.facility_id == facility_id,
                OperationalReading.timestamp >= _cutoff(SERVE_LOOKBACK_HOURS),
            )
            .order_by(OperationalReading.timestamp.asc())
        )
    )
    if not rows:
        return {}
    frame = pd.DataFrame(
        [
            {
                "timestamp": row.timestamp,
                "facility_id": row.facility_id,
                **{column: getattr(row, column) for column in OPS_COLUMNS},
            }
            for row in rows
        ]
    )
    grid = _facility_grid(frame)
    features_grid = _add_features(grid, facility_id)
    sensor_grid = _sensor_grid(db, facility_id, SERVE_LOOKBACK_HOURS)
    features_grid = _attach_sensor_features(features_grid, sensor_grid)

    required = [column for column in BASE_FEATURES + SENSOR_FEATURES if column in features_grid.columns]
    valid = features_grid.dropna(subset=required)
    if valid.empty:
        return {}
    latest = valid.iloc[-1].copy()
    if pd.isna(latest.get("ambient_temperature")):
        if fallback_temperature is not None:
            latest["ambient_temperature"] = float(fallback_temperature)
        if fallback_humidity is not None and pd.isna(latest.get("humidity")):
            latest["humidity"] = float(fallback_humidity)
        latest["ambient_x_cooling"] = (
            latest["ambient_temperature"] * latest["cooling_load"]
        )
    return {name: float(latest[name]) for name in BASE_FEATURES + SENSOR_FEATURES if name in latest}


def rolling_feature_means(
    db: Session, facility_id: int, features: list[str]
) -> dict[str, float]:
    """Mean of each feature over the last ~1 hour of grid rows (input-drift monitor)."""
    rows = list(
        db.scalars(
            select(OperationalReading)
            .where(
                OperationalReading.facility_id == facility_id,
                OperationalReading.timestamp >= _cutoff(SERVE_LOOKBACK_HOURS),
            )
            .order_by(OperationalReading.timestamp.asc())
        )
    )
    if not rows:
        return {}
    frame = pd.DataFrame(
        [
            {
                "timestamp": row.timestamp,
                "facility_id": row.facility_id,
                **{c: getattr(row, c) for c in OPS_COLUMNS},
            }
            for row in rows
        ]
    )
    grid = _facility_grid(frame)
    features_grid = _add_features(grid, facility_id)
    sensor_grid = _sensor_grid(db, facility_id, SERVE_LOOKBACK_HOURS)
    features_grid = _attach_sensor_features(features_grid, sensor_grid)
    required = [c for c in BASE_FEATURES + SENSOR_FEATURES if c in features_grid.columns]
    window = features_grid.tail(12).dropna(subset=required)
    if window.empty:
        return {}
    return {name: float(window[name].mean()) for name in features if name in window}


def grid_stats(frame: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Per-feature mean/std over the training frame (for input-drift monitoring)."""
    numeric = [column for column in frame.columns if column in BASE_FEATURES + SENSOR_FEATURES]
    return {
        name: {
            "mean": round(float(frame[name].mean()), 4),
            "std": round(float(frame[name].std()), 4),
        }
        for name in numeric
    }


def synthetic_series_frame(facility_id: int = 1, n_rows: int = 800, seed: int = 7) -> pd.DataFrame:
    """A deterministic 5-min-grid training frame (used by tests)."""
    import numpy as np

    rng = np.random.default_rng(seed)
    index = pd.date_range("2026-07-01", periods=n_rows, freq="5min", tz="UTC")
    t = np.arange(n_rows)
    hour_sin = np.sin(2.0 * np.pi * t / 288.0)
    demand = 500.0 + 80.0 * np.sin(2.0 * np.pi * t / 288.0) + rng.normal(0.0, 3.0, n_rows)
    cooling = 78.0 + 6.0 * np.sin(2.0 * np.pi * t / 288.0) + rng.normal(0.0, 1.5, n_rows)
    ambient = 30.0 + 4.0 * np.sin(2.0 * np.pi * t / 288.0) + rng.normal(0.0, 0.5, n_rows)
    frame = pd.DataFrame(
        {
            "server_load": 70.0 + rng.normal(0.0, 2.0, n_rows),
            "cooling_load": cooling,
            "water_demand": demand,
            "freshwater_intake": demand * 0.3,
            "stp_water_available": 70.0,
            "ambient_temperature": ambient,
            "humidity": 55.0,
            "tds": 950.0 + 20.0 * hour_sin + rng.normal(0.0, 5.0, n_rows),
            "blowdown_rate": demand * 0.135 + rng.normal(0.0, 5.0, n_rows),
        },
        index=index,
    )
    frame["hour_sin"] = index.hour.map(lambda h: math.sin(2.0 * math.pi * h / 24.0))
    frame["hour_cos"] = index.hour.map(lambda h: math.cos(2.0 * math.pi * h / 24.0))
    frame["day_of_week"] = index.dayofweek.astype(float)
    frame["facility_id"] = float(facility_id)
    for name in ("tds", "blowdown_rate"):
        frame[f"{name}_lag_1"] = frame[name].shift(1)
    frame["demand_lag_1"] = frame["water_demand"].shift(1)
    frame["demand_lag_6"] = frame["water_demand"].shift(6)
    frame["cooling_lag_1"] = frame["cooling_load"].shift(1)
    frame["cooling_lag_6"] = frame["cooling_load"].shift(6)
    frame["demand_roll_mean_6"] = frame["water_demand"].rolling(6).mean()
    frame["demand_roll_std_6"] = frame["water_demand"].rolling(6).std()
    frame["cooling_roll_mean_6"] = frame["cooling_load"].rolling(6).mean()
    frame["demand_trend_6"] = frame["water_demand"] - frame["demand_lag_6"]
    frame["ambient_x_cooling"] = frame["ambient_temperature"] * frame["cooling_load"]
    for target, minutes_list in HORIZONS_MINUTES.items():
        for minutes in minutes_list:
            frame[target_column(target, minutes)] = frame[target].shift(-minutes // GRID_MINUTES)
    return frame.dropna().reset_index(drop=True)