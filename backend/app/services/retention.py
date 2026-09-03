import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import Forecast, OperationalReading, SensorReading

logger = logging.getLogger("dharanetra.retention")

_RETENTION_TABLES = (SensorReading, OperationalReading, Forecast)


def purge_expired(db: Session, days: int | None = None) -> int:
    """Delete readings/forecasts older than the retention window. Returns rows removed."""
    window = days if days is not None else settings.retention_days
    cutoff = datetime.now(timezone.utc) - timedelta(days=window)
    total = 0
    for model in _RETENTION_TABLES:
        result = db.execute(delete(model).where(model.timestamp < cutoff))
        total += result.rowcount or 0
    db.commit()
    return total


async def retention_loop() -> None:
    """Background task: purge expired rows every retention_check_hours.

    Self-healing: any unhandled exception is logged and the task restarts
    after a 30-second back-off rather than dying silently.
    """
    interval = max(1, settings.retention_check_hours) * 3600
    _RESTART_DELAY = 30

    while True:
        try:
            db = SessionLocal()
            try:
                removed = purge_expired(db)
                if removed:
                    logger.info("Retention purge removed %s rows", removed)
            finally:
                db.close()
            await asyncio.sleep(interval)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Retention purge crashed — restarting in %ss", _RESTART_DELAY
            )
            await asyncio.sleep(_RESTART_DELAY)