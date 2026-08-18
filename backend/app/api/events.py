from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import WaterEvent
from app.schemas import WaterEventCreate, WaterEventOut

router = APIRouter(prefix="/events", tags=["events"])


@router.get("", response_model=list[WaterEventOut])
def list_events(
    facility_id: int = Query(..., ge=1),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db),
) -> list[WaterEvent]:
    return list(
        db.scalars(
            select(WaterEvent)
            .where(WaterEvent.facility_id == facility_id)
            .order_by(WaterEvent.timestamp.desc(), WaterEvent.id.desc())
            .limit(limit)
        ).all()
    )


@router.post("", response_model=WaterEventOut, status_code=status.HTTP_201_CREATED)
def create_event(payload: WaterEventCreate, db: Session = Depends(get_db)) -> WaterEvent:
    values = payload.model_dump()
    if values["timestamp"] is None:
        values["timestamp"] = datetime.now(timezone.utc)
    event = WaterEvent(**values)
    db.add(event)
    db.commit()
    db.refresh(event)
    return event