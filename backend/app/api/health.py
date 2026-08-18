import time

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal
from app.services import forecast as forecast_service
from app.services.feature_monitor import input_drift_summary
from app.services.metrics import registry
from app.services.mqtt_subscriber import mqtt_status

router = APIRouter(prefix="/health", tags=["health"])

STARTED_AT = time.time()


@router.get("")
def health() -> dict:
    db_ok = True
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    mqtt = mqtt_status()
    try:
        with SessionLocal() as db:
            input_drift = input_drift_summary(db)
    except Exception:
        input_drift = {"status": "UNMONITORED", "flagged": [], "monitored": [], "note": "unavailable"}
    return {
        "status": "ok" if db_ok else "degraded",
        "database": db_ok,
        "version": settings.version,
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "model_version": forecast_service.current_model_version(),
        "model_input_drift": input_drift,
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
    return Response(content=registry.render(), media_type="text/plain; version=0.0.4")