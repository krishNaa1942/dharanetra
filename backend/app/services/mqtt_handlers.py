from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Facility, OperationalReading, SensorReading
from app.schemas import OperationalReadingCreate, SensorReadingCreate

DEFAULT_LOCATION = "Hyderabad"
DEFAULT_COOLING_CAPACITY_MW = 100.0


def get_or_create_facility(db: Session, name: str) -> Facility:
    facility = db.scalars(select(Facility).where(Facility.name == name)).first()
    if facility is None:
        facility = Facility(
            name=name,
            location=DEFAULT_LOCATION,
            cooling_capacity_mw=DEFAULT_COOLING_CAPACITY_MW,
        )
        db.add(facility)
        db.commit()
        db.refresh(facility)
    return facility


def process_sensor_message(db: Session, facility_name: str, payload: dict) -> SensorReading:
    values = SensorReadingCreate.model_validate({**payload, "facility_id": 0}).model_dump()
    values["source"] = "metered"
    facility = get_or_create_facility(db, facility_name)
    if values["timestamp"] is None:
        values["timestamp"] = datetime.now(timezone.utc)
    values["facility_id"] = facility.id
    reading = SensorReading(**values)
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return reading


def process_operations_message(db: Session, facility_name: str, payload: dict) -> OperationalReading:
    values = OperationalReadingCreate.model_validate({**payload, "facility_id": 0}).model_dump()
    values["source"] = "metered"
    facility = get_or_create_facility(db, facility_name)
    if values["timestamp"] is None:
        values["timestamp"] = datetime.now(timezone.utc)
    values["facility_id"] = facility.id
    reading = OperationalReading(**values)
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return reading