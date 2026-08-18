import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.impact import NoImpactData, compute_impact

router = APIRouter(prefix="/metrics", tags=["metrics"])

BASELINE_FILE = Path(__file__).resolve().parents[3] / "ml" / "evaluation" / "baseline_comparison.json"


@router.get("/impact")
def impact_metrics(
    facility_id: int = Query(..., ge=1),
    hours: int = Query(24, ge=1, le=720),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return compute_impact(db, facility_id, hours)
    except NoImpactData as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/baseline")
def baseline_comparison() -> dict:
    if not BASELINE_FILE.exists():
        raise HTTPException(
            status_code=404,
            detail="Baseline comparison not found. Run ml/evaluation/baseline_comparison.py first.",
        )
    return json.loads(BASELINE_FILE.read_text())