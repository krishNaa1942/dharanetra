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
    """Background task: purge expired rows every retention_check_hours."""
    interval = max(1, settings.retention_check_hours) * 3600
    while True:
        try:
            db = SessionLocal()
            try:
                removed = purge_expired(db)
                if removed:
                    logger.info("Retention purge removed %s rows", removed)
            finally:
                db.close()
        except Exception:
            logger.exception("Retention purge failed")
        await asyncio.sleep(interval)