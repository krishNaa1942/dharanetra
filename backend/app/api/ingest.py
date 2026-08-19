import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Facility, OperationalReading, SensorReading
from app.schemas import OperationalReadingCreate, PilotIngestOut, SensorReadingCreate

router = APIRouter(prefix="/ingest", tags=["ingest"])

SENSOR_FIELDS = ("ph", "tds", "orp", "conductivity", "temperature", "flow_rate", "blowdown_rate")
SENSOR_OPTIONAL = ("calcium_hardness_mgl", "alkalinity_mgl")
OPERATIONS_FIELDS = (
    "server_load",
    "cooling_load",
    "water_demand",
    "freshwater_intake",
    "stp_water_available",
    "ambient_temperature",
    "humidity",
)
OPS_OPTIONAL = ("ambient_temperature", "humidity")


def _parse_timestamp(value: str) -> datetime:
    ts = datetime.fromisoformat(value.strip())
    if ts.tzinfo is not None:
        ts = ts.astimezone(timezone.utc).replace(tzinfo=None)
    return ts


@router.post("/pilot", response_model=PilotIngestOut)
def ingest_pilot_csv(
    facility_id: int = Form(..., ge=1),
    source: str = Form("metered"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> PilotIngestOut:
    if source not in ("simulated", "metered"):
        raise HTTPException(status_code=422, detail="source must be 'simulated' or 'metered'")
    if db.get(Facility, facility_id) is None:
        raise HTTPException(status_code=404, detail="Facility not found")

    raw = file.file.read()
    if not raw:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None or "timestamp" not in reader.fieldnames:
        raise HTTPException(status_code=422, detail="CSV must have a 'timestamp' column")

    headers = {name.strip() for name in reader.fieldnames}
    sensor_family = SENSOR_FIELDS and set(SENSOR_FIELDS).issubset(headers)
    ops_family = OPERATIONS_FIELDS and set(OPERATIONS_FIELDS[:4]).issubset(headers)
    if sensor_family and ops_family:
        raise HTTPException(status_code=422, detail="File mixes sensor and operations columns")
    if not sensor_family and not ops_family:
        raise HTTPException(
            status_code=422,
            detail="CSV is missing required columns; see docs/pilot/ingestion.md for the template",
        )

    table = "sensor_readings" if sensor_family else "operational_readings"
    model = SensorReading if sensor_family else OperationalReading
    rows_total = 0
    rows_inserted = 0
    rows_skipped = 0
    errors: list[dict] = []

    for row in reader:
        rows_total += 1
        line = reader.line_num
        try:
            values = {
                "facility_id": facility_id,
                "timestamp": _parse_timestamp(row["timestamp"]),
                "source": source,
            }
            for field in (SENSOR_FIELDS if sensor_family else OPERATIONS_FIELDS):
                if field in row and row[field].strip() != "":
                    values[field] = row[field]
            if sensor_family:
                for field in SENSOR_OPTIONAL:
                    if field in row and row[field].strip() != "":
                        values[field] = row[field]
            if sensor_family:
                payload = SensorReadingCreate(**values)
            else:
                payload = OperationalReadingCreate(**values)
        except (ValidationError, ValueError) as exc:
            errors.append({"row": line, "message": str(exc)})
            continue

        exists = db.scalars(
            select(model).where(
                model.facility_id == facility_id,
                model.timestamp == payload.timestamp,
                model.source == source,
            )
        ).first()
        if exists is not None:
            rows_skipped += 1
            continue

        db.add(model(**payload.model_dump()))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            rows_skipped += 1
            continue
        rows_inserted += 1

    return PilotIngestOut(
        facility_id=facility_id,
        source=source,
        table=table,
        rows_total=rows_total,
        rows_inserted=rows_inserted,
        rows_skipped=rows_skipped,
        errors=errors,
    )