from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.twin import compute_twin_state

router = APIRouter(prefix="/twin", tags=["twin"])


@router.get("")
def twin_state(
    facility_id: int = Query(..., ge=1),
    db: Session = Depends(get_db),
) -> dict:
    """Mass-balance model of the cooling-water loop for a facility."""
    return compute_twin_state(db, facility_id)