from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Facility
from app.schemas import FacilityCreate, FacilityOut

router = APIRouter(prefix="/facilities", tags=["facilities"])


@router.get("", response_model=list[FacilityOut])
def list_facilities(db: Session = Depends(get_db)) -> list[Facility]:
    return list(db.scalars(select(Facility).order_by(Facility.id)).all())


@router.post("", response_model=FacilityOut, status_code=status.HTTP_201_CREATED)
def create_facility(payload: FacilityCreate, db: Session = Depends(get_db)) -> Facility:
    existing = db.scalars(select(Facility).where(Facility.name == payload.name)).first()
    if existing is not None:
        return existing
    facility = Facility(**payload.model_dump())
    db.add(facility)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        facility = db.scalars(select(Facility).where(Facility.name == payload.name)).first()
        return facility
    db.refresh(facility)
    return facility


@router.get("/{facility_id}", response_model=FacilityOut)
def get_facility(facility_id: int, db: Session = Depends(get_db)) -> Facility:
    facility = db.get(Facility, facility_id)
    if facility is None:
        raise HTTPException(status_code=404, detail="Facility not found")
    return facility