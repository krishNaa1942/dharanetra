from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SimulatorControl
from app.schemas import SimulatorControlOut
from simulator.scenarios import SCENARIOS

router = APIRouter(prefix="/simulator", tags=["simulator"])


class ScenarioRequest(BaseModel):
    facility_id: int
    scenario: str


@router.get("/control", response_model=SimulatorControlOut)
def get_control(
    facility_id: int = Query(..., ge=1),
    db: Session = Depends(get_db),
) -> SimulatorControl:
    control = db.scalars(
        select(SimulatorControl).where(SimulatorControl.facility_id == facility_id)
    ).first()
    if control is None:
        return SimulatorControl(
            facility_id=facility_id, scenario="NORMAL", updated_at=datetime.now(timezone.utc)
        )
    return control


@router.post("/control", response_model=SimulatorControlOut)
def set_control(payload: ScenarioRequest, db: Session = Depends(get_db)) -> SimulatorControl:
    if payload.scenario not in SCENARIOS:
        raise HTTPException(status_code=422, detail=f"Unknown scenario. Choose from {sorted(SCENARIOS)}")
    control = db.scalars(
        select(SimulatorControl).where(SimulatorControl.facility_id == payload.facility_id)
    ).first()
    if control is None:
        control = SimulatorControl(facility_id=payload.facility_id, scenario=payload.scenario)
        db.add(control)
    else:
        control.scenario = payload.scenario
        control.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(control)
    return control