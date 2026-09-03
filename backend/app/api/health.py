import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal
from app.services import forecast as forecast_service
from app.services.feature_monitor import input_drift_summary
from app.services.metrics import registry
from app.services.mqtt_subscriber import mqtt_status
from app.services.weather import weather_cache_info

router = APIRouter(prefix="/health", tags=["health"])

STARTED_AT = time.time()

# Path to the trained model metadata — used to check model readiness without
# triggering a full model load (which is expensive).
_MODEL_DIR = (
    Path(settings.ml_model_dir)
    if settings.ml_model_dir
    else Path(__file__).resolve().parents[3] / "ml" / "models"
)


def _model_ready() -> bool:
    """True only when the demand model metadata file exists on disk."""
    return (_MODEL_DIR / "demand_metadata.json").exists()


def _simulator_active(freshness_seconds: int = 120) -> bool:
    """True when any sensor reading was written within the last `freshness_seconds`."""
    from app.models import SensorReading  # local import to avoid circular deps

    cutoff = datetime.now(timezone.utc) - timedelta(seconds=freshness_seconds)
    cutoff_naive = cutoff.replace(tzinfo=None)
    try:
        with SessionLocal() as db:
            row = db.execute(
                text(
                    "SELECT MAX(timestamp) FROM sensor_readings "
                    "WHERE timestamp >= :cutoff"
                ),
                {"cutoff": cutoff_naive},
            ).scalar()
            return row is not None
    except Exception:
        return False


@router.get("")
def health() -> dict:
    # ── Database probe ─────────────────────────────────────────────────────────
    db_ok = True
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False

    # ── Model readiness ────────────────────────────────────────────────────────
    model_ready = _model_ready()

    # ── Simulator activity ─────────────────────────────────────────────────────
    sim_active = _simulator_active()

    # ── MQTT status ───────────────────────────────────────────────────────────
    mqtt = mqtt_status()

    # ── Drift summary ─────────────────────────────────────────────────────────
    try:
        with SessionLocal() as db:
            input_drift = input_drift_summary(db)
    except Exception:
        input_drift = {
            "status": "UNMONITORED",
            "flagged": [],
            "monitored": [],
            "note": "unavailable",
        }

    # ── Overall status ────────────────────────────────────────────────────────
    # Degrade if DB is down or the model has never been trained.
    status_str = "ok" if (db_ok and model_ready) else "degraded"

    return {
        "status": status_str,
        "database": db_ok,
        "model_ready": model_ready,
        "simulator_active": sim_active,
        "version": settings.version,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "model_version": forecast_service.current_model_version(),
        "model_input_drift": input_drift,
        "weather_cache": weather_cache_info(),
        "retention": {
            "enabled": settings.retention_days > 0,
            "days": settings.retention_days,
            "check_hours": settings.retention_check_hours,
        },
        "auto_retrain": {
            "enabled": settings.auto_retrain_enabled,
            "check_hours": settings.auto_retrain_check_hours,
        },
        "mqtt": mqtt,
    }


@router.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    registry.gauge(
        "dharanetra_uptime_seconds",
        "API process uptime",
        round(time.time() - STARTED_AT, 3),
    )
    registry.gauge(
        "dharanetra_model_ready",
        "1 if the demand forecast model is loaded, 0 otherwise",
        1 if _model_ready() else 0,
    )
    registry.gauge(
        "dharanetra_simulator_active",
        "1 if a sensor reading arrived in the last 120s",
        1 if _simulator_active() else 0,
    )
    return Response(content=registry.render(), media_type="text/plain; version=0.0.4")