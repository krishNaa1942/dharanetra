"""Input-drift monitoring: are the features the serving model sees today still
close to what it was trained on?

Each retrain stores per-feature mean/std (metadata `feature_stats`). Live, we
compute the rolling mean of every feature over the last ~1 hour of 5-minute
grid rows and z-score it against the training distribution. When two or more
meaningful features sit >3 sigma off, the model's inputs have shifted and the
forecast can no longer be trusted even if its error hasn't surfaced yet.
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Facility
from app.services import forecast as forecast_service
from app.services.features import DISCRETE_FEATURES, rolling_feature_means

logger = logging.getLogger("dharanetra.feature_monitor")

DRIFT_Z_THRESHOLD = 3.0
MIN_FLAGGED_FEATURES = 2

STATUS_UNMONITORED = "UNMONITORED"
STATUS_OK = "OK"
STATUS_DRIFT = "DRIFT"


def input_drift_summary(db: Session, facility_id: int | None = None) -> dict:
    try:
        metadata = forecast_service._load_artifacts()["metadata"]
    except forecast_service.ForecastUnavailable:
        return _empty(STATUS_UNMONITORED, "no model artifacts")
    if metadata.get("schema_version", 1) < 2 or not metadata.get("feature_stats"):
        return _empty(STATUS_UNMONITORED, "model predates input-drift monitoring")

    stats = metadata["feature_stats"]
    monitored = [
        name for name in stats if name not in DISCRETE_FEATURES and stats[name]["std"] > 1e-6
    ]
    if not monitored:
        return _empty(STATUS_UNMONITORED, "no monitored continuous features")

    facility_ids = (
        [facility_id]
        if facility_id is not None
        else list(db.scalars(select(Facility.id).order_by(Facility.id.asc())))
    )
    flagged: list[dict] = []
    latest_status = STATUS_OK
    for fid in facility_ids:
        live = rolling_feature_means(db, fid, monitored)
        if not live:
            continue
        for name in monitored:
            if name not in live:
                continue
            z = abs(live[name] - stats[name]["mean"]) / stats[name]["std"]
            if z > DRIFT_Z_THRESHOLD:
                flagged.append(
                    {
                        "feature": name,
                        "z_score": round(float(z), 2),
                        "live_mean": round(float(live[name]), 2),
                        "train_mean": stats[name]["mean"],
                    }
                )
        if len(flagged) >= MIN_FLAGGED_FEATURES:
            latest_status = STATUS_DRIFT
    flagged = sorted(flagged, key=lambda item: item["z_score"], reverse=True)
    return {
        "status": latest_status,
        "flagged": flagged[:10],
        "monitored": monitored,
        "note": (
            f"{len(flagged)} feature mean(s) beyond {DRIFT_Z_THRESHOLD:.0f} sigma of training"
            if latest_status == STATUS_DRIFT
            else "live feature means within range of training"
        ),
    }


def _empty(status: str, note: str) -> dict:
    return {"status": status, "flagged": [], "monitored": [], "note": note}