from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.twin_calibration import (
    apply_twin_parameters,
    compute_closure,
    fit_tds_tau,
    get_twin_parameters,
)
from app.services.twin_model import CALIBRATABLE_FIELDS

router = APIRouter(prefix="/twin", tags=["twin"])

FacilityId = Annotated[int, Query(ge=1)]


@router.get("")
def twin_state(
    facility_id: FacilityId,
    db: Session = Depends(get_db),
) -> dict:
    """Mass-balance model of the cooling-water loop for a facility."""
    from app.services.twin import compute_twin_state

    return compute_twin_state(db, facility_id)


class TwinParameterUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    makeup_tds_ppm: float | None = Field(default=None, gt=0, le=5000)
    recirculation_lpm_per_mw: float | None = Field(default=None, gt=0, le=500)
    evaporation_fraction: float | None = Field(default=None, ge=0, le=0.1)
    drift_fraction: float | None = Field(default=None, ge=0, le=0.1)
    system_volume_l_per_mw: float | None = Field(default=None, gt=0, le=10000)
    max_cycles: float | None = Field(default=None, gt=1, le=50)
    zld_processing_lpm_per_mw: float | None = Field(default=None, ge=0, le=50)
    tds_tolerance_pct: float | None = Field(default=None, gt=0, le=50)
    rising_slope_ppm_per_min: float | None = Field(default=None, gt=0, le=10)
    tau_minutes: float | None = Field(default=None, gt=0, le=100000)


@router.get("/calibration")
def twin_calibration(
    facility_id: FacilityId,
    db: Session = Depends(get_db),
) -> dict:
    """Per-facility twin parameters plus closure and fitted-tau report."""
    params, meta = get_twin_parameters(db, facility_id)
    closure = compute_closure(db, facility_id, params)
    fit = fit_tds_tau(db, facility_id, params)
    return {
        "facility_id": facility_id,
        "source": meta["source"],
        "updated_at": meta["updated_at"].isoformat() if meta["updated_at"] is not None else None,
        "parameters": {
            **{k: round(getattr(params, k), 6) for k in CALIBRATABLE_FIELDS},
            "tau_minutes": meta["tau_minutes"],
        },
        "closure": closure,
        "fit": fit,
    }


@router.put("/calibration")
def update_twin_calibration(
    facility_id: FacilityId,
    updates: TwinParameterUpdate,
    db: Session = Depends(get_db),
) -> dict:
    """Apply per-facility twin parameter overrides (partial update)."""
    values = {k: v for k, v in updates.model_dump().items() if v is not None}
    if not values:
        raise HTTPException(status_code=422, detail="No twin parameters to update")
    params, meta = apply_twin_parameters(db, facility_id, values)
    closure = compute_closure(db, facility_id, params)
    fit = fit_tds_tau(db, facility_id, params)
    return {
        "facility_id": facility_id,
        "source": meta["source"],
        "updated_at": meta["updated_at"].isoformat() if meta["updated_at"] is not None else None,
        "parameters": {
            **{k: round(getattr(params, k), 6) for k in CALIBRATABLE_FIELDS},
            "tau_minutes": meta["tau_minutes"],
        },
        "closure": closure,
        "fit": fit,
    }