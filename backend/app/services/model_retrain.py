"""Retraining pipeline: train a demand-forecast model on live DB data and gate promotion.

Drift detection (verification.py) tells operators *when* the serving model degrades;
this service closes the loop — refit on recent realized readings and only promote
the new version if it beats both the serving model and a persistence baseline.

All training happens on the same 5-minute grid used at serving time (features.py),
so the trained horizon (30/60/120 min) is exactly what verification scores against.
"""

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import Facility, ModelVersion
from app.services import forecast as forecast_service
from app.services.features import (
    BASE_FEATURES,
    HORIZONS_MINUTES,
    SENSOR_FEATURES,
    build_training_frame,
    grid_stats,
    target_column,
)

logger = logging.getLogger("dharanetra.model_retrain")

MODEL_NAME = "gradient_boosting_quantile"
POINT_ALPHA = 0.5
WIDTH_ALPHA = 0.8
SEED = 42
ESTIMATORS = 300
ORIGINS = [
    ("origin_60", 0.60),
    ("origin_75", 0.75),
    ("origin_90", 0.90),
]
TEST_FRACTION = 0.10
MIN_TRAIN_GRID_ROWS = 200
MIN_BLOWDOWN_ROWS = 120
AUTO_RETRAIN_COOLDOWN_HOURS = 24
PROMOTION_MIN_IMPROVEMENT_PCT = 3.0


class RetrainUnavailable(Exception):
    pass


def _metrics(y_true, y_pred) -> dict:
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 2),
        "rmse": round(float(root_mean_squared_error(y_true, y_pred)), 2),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
    }


def _persistence_metrics(test_df: pd.DataFrame, target: str, minutes: int) -> dict:
    """'Repeat the last observed value' baseline on the same test rows.

    The predictor is the value at the same row's bucket (known at forecast
    time); the actual is the value exactly `minutes` later.
    """
    actual = test_df[target_column(target, minutes)]
    baseline = test_df[target]
    paired = pd.concat([actual, baseline], axis=1).dropna()
    if paired.empty:
        return {"mae": None, "rmse": None, "r2": None}
    return _metrics(paired.iloc[:, 0].to_numpy(), paired.iloc[:, 1].to_numpy())


def _target_plan(frame: pd.DataFrame) -> dict[str, list[int]]:
    """(target -> horizons) that this frame can actually train on."""
    plan: dict[str, list[int]] = {}
    for target, minutes_list in HORIZONS_MINUTES.items():
        if target_column(target, minutes_list[0]) not in frame.columns:
            continue
        plan[target] = minutes_list
    if (
        plan.get("blowdown_rate")
        and int(frame[target_column("blowdown_rate", 30)].notna().sum()) < MIN_BLOWDOWN_ROWS
    ):
        del plan["blowdown_rate"]
    return plan


def _walk_forward_fit(frame: pd.DataFrame, features: list[str], plan: dict[str, list[int]]) -> dict:
    """Walk-forward validation over 3 origins; returns final models + aggregate metrics."""
    fitted: dict = {}
    metrics: dict = {}
    persistence: dict = {}
    importance: dict = {}

    for target, minutes_list in plan.items():
        for minutes in minutes_list:
            col = target_column(target, minutes)
            labeled = frame.dropna(subset=[col]).reset_index(drop=True)
            if len(labeled) < 60:
                continue
            aggregate_points: list[float] = []
            aggregate_actuals: list[float] = []
            for name, origin in ORIGINS:
                split_at = int(len(labeled) * origin)
                train_df = labeled.iloc[:split_at]
                test_df = labeled.iloc[split_at : split_at + int(len(labeled) * TEST_FRACTION) + 1]
                if len(train_df) < 60 or len(test_df) < 10:
                    continue
                X_train = train_df[features].to_numpy()
                y_train = train_df[col].to_numpy()
                X_test = test_df[features].to_numpy()
                y_test = test_df[col].to_numpy()
                point_model = GradientBoostingRegressor(
                    n_estimators=ESTIMATORS,
                    random_state=SEED,
                    loss="quantile",
                    alpha=POINT_ALPHA,
                )
                point_model.fit(X_train, y_train)
                fitted[(target, minutes, "q50")] = point_model
                if minutes == 30 and target in ("water_demand", "cooling_load"):
                    residual_width = np.abs(y_train - point_model.predict(X_train))
                    width_model = GradientBoostingRegressor(
                        n_estimators=ESTIMATORS,
                        random_state=SEED,
                        loss="quantile",
                        alpha=WIDTH_ALPHA,
                    )
                    width_model.fit(X_train, residual_width)
                    fitted[(target, minutes, "width")] = width_model
                aggregate_points.extend(point_model.predict(X_test).tolist())
                aggregate_actuals.extend(y_test.tolist())
                baseline = _persistence_metrics(test_df, target, minutes)
                persistence.setdefault(target, {})[minutes] = baseline
                if name == "origin_90":
                    importance[target] = [
                        {"feature": feature, "importance": round(float(w), 4)}
                        for feature, w in zip(
                            features,
                            fitted[(target, minutes, "q50")].feature_importances_,
                        )
                    ]
            if aggregate_points:
                metrics.setdefault(target, {})[minutes] = _metrics(
                    np.asarray(aggregate_actuals), np.asarray(aggregate_points)
                )
    return {"fitted": fitted, "metrics": metrics, "persistence": persistence, "importance": importance}


def _sanity_ok(fitted: dict, frame: pd.DataFrame, features: list[str]) -> bool:
    """Predictions must land in physically plausible ranges for this facility."""
    if all((target, 30, "q50") not in fitted for target in ("cooling_load", "water_demand")):
        return True
    sample = frame[features].iloc[-min(300, len(frame)) :].to_numpy()
    if len(sample) == 0:
        return False
    for target, key in (("cooling_load", "q50"), ("water_demand", "q50")):
        if (target, 30, key) not in fitted:
            continue
        predicted = fitted[(target, 30, key)].predict(sample)
        if target == "cooling_load":
            p10 = float(np.percentile(predicted, 10))
            p90 = float(np.percentile(predicted, 90))
            if not (20.0 <= p10 and p90 <= 120.0):
                return False
        else:
            if float(predicted.min()) <= 0.0 or float(np.percentile(predicted, 95)) > 5000.0:
                return False
    return True


def train_models(frame: pd.DataFrame) -> dict:
    if len(frame) < MIN_TRAIN_GRID_ROWS:
        raise RetrainUnavailable(
            f"Not enough grid rows to train: {len(frame)} < {MIN_TRAIN_GRID_ROWS} "
            f"(need ~{MIN_TRAIN_GRID_ROWS * 5 / 60:.0f}h of telemetry at {5}-minute cadence)."
        )
    feature_columns = [column for column in BASE_FEATURES + SENSOR_FEATURES if column in frame.columns]
    plan = _target_plan(frame)
    if "water_demand" not in plan:
        raise RetrainUnavailable("No water_demand targets available — cannot train.")
    result = _walk_forward_fit(frame, feature_columns, plan)
    if not result["metrics"] or "water_demand" not in result["metrics"]:
        raise RetrainUnavailable("Walk-forward validation produced no usable test segments.")
    sanity_ok = _sanity_ok(result["fitted"], frame, feature_columns)
    return {
        "models": result["fitted"],
        "metrics": result["metrics"],
        "persistence": result["persistence"],
        "importance": result["importance"],
        "features": feature_columns,
        "train_rows": len(frame),
        "test_rows": sum(
            len(entry.get("_points", []))
            for entry in sum((list(target.values()) for target in result["metrics"].values()), [])
        )
        or int(len(frame) * TEST_FRACTION),
        "sanity_ok": sanity_ok,
    }


def _load_current_metrics() -> dict | None:
    try:
        metadata = forecast_service._load_artifacts()["metadata"]
        metrics = metadata["metrics"]
    except forecast_service.ForecastUnavailable:
        return None
    normalized: dict = {}
    for target, entry in metrics.items():
        if entry is None:
            continue
        if isinstance(entry, dict) and entry.get("horizons"):
            normalized[target] = {
                int(minutes): value for minutes, value in entry["horizons"].items()
            }
        else:
            normalized[target] = {30: entry}
    return normalized or None


def promotion_decision(
    new_metrics: dict,
    new_baseline: dict,
    current_metrics: dict | None,
    sanity_ok: bool,
    current_trustworthy: bool = True,
) -> tuple[bool, str]:
    if not sanity_ok:
        return False, "sanity check failed (predicted ranges implausible); serving version kept"
    demand_mae = new_metrics["water_demand"][30]["mae"]
    persistence_mae = new_baseline["water_demand"][30]["mae"]
    if persistence_mae is not None and demand_mae >= persistence_mae:
        return False, (
            f"demand MAE {demand_mae} does not beat repeat-last-value persistence "
            f"({persistence_mae}); not trustworthy — serving version kept"
        )
    if current_metrics is None:
        return True, "no serving model yet; first promotion"
    if not current_trustworthy:
        if persistence_mae is None:
            return False, "no trustworthy baseline or serving metrics available; serving version kept"
        improvement = (persistence_mae - demand_mae) / persistence_mae * 100.0
        if improvement >= PROMOTION_MIN_IMPROVEMENT_PCT:
            return True, (
                f"demand MAE {demand_mae} vs persistence {persistence_mae} "
                f"({improvement:.1f}% better, min {PROMOTION_MIN_IMPROVEMENT_PCT}%)"
            )
        return False, (
            f"demand MAE {demand_mae} vs persistence {persistence_mae} "
            f"({improvement:.1f}% — below {PROMOTION_MIN_IMPROVEMENT_PCT}% threshold); serving version kept"
        )
    current_demand_mae = current_metrics["water_demand"][30]["mae"]
    if current_demand_mae:
        improvement = (current_demand_mae - demand_mae) / current_demand_mae * 100.0
    else:
        improvement = 0.0
    if improvement >= PROMOTION_MIN_IMPROVEMENT_PCT:
        return True, (
            f"demand MAE {demand_mae} vs serving {current_demand_mae} "
            f"({improvement:.1f}% better, min {PROMOTION_MIN_IMPROVEMENT_PCT}%)"
        )
    return False, (
        f"demand MAE {demand_mae} vs serving {current_demand_mae} "
        f"({improvement:.1f}% — below {PROMOTION_MIN_IMPROVEMENT_PCT}% threshold); serving version kept"
    )


def _next_version(current: str | None) -> str:
    version = 1
    if current:
        match = re.search(r"-v(\d+)$", current)
        version = int(match.group(1)) + 1 if match else 1
    return f"{MODEL_NAME}-v{version}"


def _model_key(target: str, minutes: int, quantile_key: str) -> str:
    return f"{target}_{quantile_key}_{minutes}"


def _persist(version: str, result: dict, frame: pd.DataFrame, models_dir: Path) -> None:
    models_dir.mkdir(parents=True, exist_ok=True)
    model_files: dict = {}
    for (target, minutes, quantile_key), estimator in result["models"].items():
        name = f"{_model_key(target, minutes, quantile_key)}.joblib"
        joblib.dump(estimator, models_dir / name)
        model_files.setdefault(target, {}).setdefault(str(minutes), {})[quantile_key] = name

    cooling_30 = result["metrics"].get("cooling_load", {}).get(30)
    demand_30 = result["metrics"].get("water_demand", {}).get(30)
    demand_60 = result["metrics"].get("water_demand", {}).get(60)
    demand_120 = result["metrics"].get("water_demand", {}).get(120)
    blowdown_30 = result["metrics"].get("blowdown_rate", {}).get(30)

    metadata = {
        "model": MODEL_NAME,
        "model_version": version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "schema_version": 2,
        "grid_minutes": 5,
        "horizon_minutes": 30,
        "horizons": {
            target: [int(minutes) for minutes in entry.keys()]
            for target, entry in model_files.items()
        },
        "features": result["features"],
        "models": model_files,
        "metrics": {
            "water_demand": {
                **demand_30,
                "source": "live_retrain",
                "walk_forward_origins": list(ORIGINS),
                "horizons": {"30": demand_30, "60": demand_60, "120": demand_120},
            },
            "cooling_load": {**cooling_30, "source": "live_retrain", "walk_forward_origins": list(ORIGINS)},
            "blowdown_rate": ({**blowdown_30, "source": "live_retrain"} if blowdown_30 else None),
        },
        "baseline_persistence": {
            target: {str(minutes): value for minutes, value in entry.items()}
            for target, entry in result["persistence"].items()
        },
        "feature_importance": {
            target: sorted(entry, key=lambda item: item["importance"], reverse=True)[:10]
            for target, entry in result["importance"].items()
        },
        "feature_stats": grid_stats(frame),
        "rows": int(len(frame)),
        "train_rows": result["train_rows"],
        "test_rows": result["test_rows"],
        "split": TEST_FRACTION,
        "origins": [name for name, _ in ORIGINS],
        "seed": SEED,
        "source": "live_retrain",
    }
    (models_dir / "demand_metadata.json").write_text(json.dumps(metadata, indent=2))


def _record_history(
    db: Session,
    version: str,
    result: dict,
    trained_at: datetime,
    promoted: bool,
    reason: str,
) -> None:
    db.add(
        ModelVersion(
            model_version=version,
            trained_at=trained_at,
            train_rows=result["train_rows"],
            test_rows=result["test_rows"],
            demand_mae=result["metrics"]["water_demand"][30]["mae"],
            demand_rmse=result["metrics"]["water_demand"][30]["rmse"],
            demand_r2=result["metrics"]["water_demand"][30]["r2"],
            cooling_mae=result["metrics"]["cooling_load"][30]["mae"],
            cooling_rmse=result["metrics"]["cooling_load"][30]["rmse"],
            cooling_r2=result["metrics"]["cooling_load"][30]["r2"],
            promoted=promoted,
            reason=reason,
        )
    )
    db.commit()


def _trained_within_hours(db: Session, hours: int) -> bool:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    count = db.scalar(
        select(ModelVersion.id)
        .where(ModelVersion.trained_at >= cutoff)
        .order_by(ModelVersion.trained_at.desc())
        .limit(1)
    )
    return count is not None


def maybe_auto_retrain(db: Session) -> dict | None:
    """Per-facility drift check → gated retrain. Returns the retrain result, or None when healthy."""
    from app.services.metrics import registry
    from app.services.verification import STATUS_DRIFT, forecast_accuracy

    facility_ids = list(db.scalars(select(Facility.id).order_by(Facility.id.asc())))
    if not facility_ids:
        return None
    statuses: list[tuple[int, list[str]]] = []
    for facility_id in facility_ids:
        accuracy = forecast_accuracy(db, facility_id, hours=168, limit=500)
        target_statuses = [metric["status"] for metric in accuracy["summary"].values()]
        statuses.append((facility_id, target_statuses))
    any_drift = any(STATUS_DRIFT in row_statuses for _, row_statuses in statuses)
    registry.gauge(
        "dharanetra_model_drift_status",
        "1 when any forecast target is flagged DRIFT, 0 otherwise",
        1.0 if any_drift else 0.0,
    )
    if not any_drift:
        return None
    logger.warning(
        "Forecast drift detected (%s); triggering retrain",
        {fid: row_statuses for fid, row_statuses in statuses},
    )
    if _trained_within_hours(db, AUTO_RETRAIN_COOLDOWN_HOURS):
        logger.info(
            "Auto-retrain skipped: model trained within the last %sh cooldown",
            AUTO_RETRAIN_COOLDOWN_HOURS,
        )
        return {
            "model_version": None,
            "promoted": False,
            "reason": f"auto-retrain cooldown ({AUTO_RETRAIN_COOLDOWN_HOURS}h since last training)",
            "skipped": True,
        }
    result = retrain(db)
    registry.counter("dharanetra_retrains_total", "Automatic model retrain runs")
    return result


async def auto_retrain_loop() -> None:
    """Background task: check drift on a schedule and retrain when flagged."""
    interval = max(1.0, settings.auto_retrain_check_hours) * 3600.0
    while True:
        try:
            db = SessionLocal()
            try:
                result = maybe_auto_retrain(db)
                if result:
                    logger.info(
                        "Auto-retrain -> %s promoted=%s (%s)",
                        result["model_version"],
                        result["promoted"],
                        result["reason"],
                    )
            finally:
                db.close()
        except Exception:
            logger.warning(
                "Auto-retrain check failed (data or model unavailable for one or more facilities)",
                exc_info=True,
            )
        await asyncio.sleep(interval)


def retrain(db: Session, facility_id: int | None = None, models_dir: Path | None = None) -> dict:
    started = time.perf_counter()
    frame, sensor_ok = build_training_frame(db, facility_id)
    if frame.empty:
        raise RetrainUnavailable(
            "No grid rows in the training window. Seed operational data first with the sensor simulator."
        )
    try:
        result = train_models(frame)
    except RetrainUnavailable:
        raise
    if not sensor_ok:
        logger.info(
            "TDS/blowdown sensor coverage too low — trained without sensor features and blowdown target"
        )

    current_metrics = _load_current_metrics()
    current_version = forecast_service.current_model_version()
    promoted, reason = promotion_decision(
        result["metrics"],
        result["persistence"],
        current_metrics,
        result["sanity_ok"],
        current_trustworthy=forecast_service.is_v2() if current_metrics else True,
    )

    version = _next_version(current_version)
    trained_at = datetime.now(timezone.utc)
    if promoted:
        target_dir = models_dir or forecast_service.MODEL_DIR
        _persist(version, result, frame, target_dir)
        forecast_service.reset_model_cache()
    _record_history(db, version, result, trained_at, promoted, reason)

    return {
        "model_version": version,
        "promoted": promoted,
        "reason": reason,
        "train_rows": result["train_rows"],
        "test_rows": result["test_rows"],
        "metrics": result["metrics"],
        "persistence": result["persistence"],
        "features": result["features"],
        "sanity_ok": result["sanity_ok"],
        "elapsed_seconds": round(time.perf_counter() - started, 1),
    }