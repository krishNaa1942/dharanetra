from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SensorReading
from app.services.decision import NoQualityData, evaluate_and_decide, latest_decision
from app.services.water_quality import assess_water_quality

router = APIRouter(prefix="/water-quality", tags=["water-quality"])


class DecisionEvaluateRequest(BaseModel):
    facility_id: int = Field(ge=1)
    request_id: str | None = Field(default=None, max_length=64, description="Idempotency key")


@router.get("/current")
def current_water_quality(
    facility_id: int = Query(..., ge=1),
    db: Session = Depends(get_db),
) -> dict:
    sensor = (
        db.query(SensorReading)
        .filter(SensorReading.facility_id == facility_id)
        .order_by(SensorReading.timestamp.desc(), SensorReading.id.desc())
        .first()
    )
    if sensor is None:
        raise HTTPException(status_code=404, detail="No sensor readings for facility")
    assessment = assess_water_quality(
        sensor.ph,
        sensor.tds,
        sensor.orp,
        sensor.conductivity,
        sensor.temperature,
        sensor.calcium_hardness_mgl,
        sensor.alkalinity_mgl,
    )
    return {
        "facility_id": facility_id,
        "timestamp": sensor.timestamp.isoformat(),
        "score": assessment.score,
        "band": assessment.band,
        "components": assessment.components,
        "indices": assessment.indices,
        "checks": assessment.checks,
        "note": assessment.note,
        "readings": {
            "ph": sensor.ph,
            "tds": sensor.tds,
            "orp": sensor.orp,
            "conductivity": sensor.conductivity,
            "temperature": sensor.temperature,
            "flow_rate": sensor.flow_rate,
            "blowdown_rate": sensor.blowdown_rate,
            "calcium_hardness_mgl": sensor.calcium_hardness_mgl,
            "alkalinity_mgl": sensor.alkalinity_mgl,
        },
    }


@router.get("/decision/current")
def current_decision(
    facility_id: int = Query(..., ge=1),
    db: Session = Depends(get_db),
) -> dict:
    """Read-only: evaluate the latest telemetry without persisting anything."""
    try:
        return latest_decision(db, facility_id)
    except NoQualityData as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/decision/evaluate")
def evaluate_decision(
    payload: DecisionEvaluateRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Persist a decision row + ledger event. Replays (no duplicate writes) when
    the same `request_id` is submitted again."""
    try:
        return evaluate_and_decide(db, payload.facility_id, request_id=payload.request_id)
    except NoQualityData as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc