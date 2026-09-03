from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Facility, SensorReading
from app.schemas import SensorReadingCreate, SensorReadingOut

router = APIRouter(prefix="/sensors", tags=["sensors"])


@router.post("", response_model=SensorReadingOut, status_code=status.HTTP_201_CREATED)
def create_sensor_reading(payload: SensorReadingCreate, db: Session = Depends(get_db)) -> SensorReading:
    if db.get(Facility, payload.facility_id) is None:
        raise HTTPException(status_code=404, detail=f"Facility {payload.facility_id} not found")
    values = payload.model_dump()
    ts = values["timestamp"]
    if ts is None:
        values["timestamp"] = datetime.now(timezone.utc).replace(tzinfo=None)
    elif ts.tzinfo is not None:
        values["timestamp"] = ts.astimezone(timezone.utc).replace(tzinfo=None)
    reading = SensorReading(**values)
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return reading


@router.get("/latest", response_model=SensorReadingOut)
def latest_sensor_reading(
    facility_id: int = Query(..., ge=1), db: Session = Depends(get_db)
) -> SensorReading:
    reading = db.scalars(
        select(SensorReading)
        .where(SensorReading.facility_id == facility_id)
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .limit(1)
    ).first()
    if reading is None:
        raise HTTPException(status_code=404, detail="No sensor readings for facility")
    return reading


@router.get("/history", response_model=list[SensorReadingOut])
def sensor_reading_history(
    facility_id: int = Query(..., ge=1),
    limit: int = Query(200, ge=1, le=20000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
) -> list[SensorReading]:
    return list(
        db.scalars(
            select(SensorReading)
            .where(SensorReading.facility_id == facility_id)
            .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )