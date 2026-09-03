import csv
import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError
from sqlalchemy import select, tuple_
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

_BATCH_SIZE = 500  # rows per bulk-insert batch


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
    # ── Validate inputs ────────────────────────────────────────────────────────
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
    sensor_family = set(SENSOR_FIELDS).issubset(headers)
    ops_family = set(OPERATIONS_FIELDS[:4]).issubset(headers)
    if sensor_family and ops_family:
        raise HTTPException(status_code=422, detail="File mixes sensor and operations columns")
    if not sensor_family and not ops_family:
        raise HTTPException(
            status_code=422,
            detail="CSV is missing required columns; see docs/pilot/ingestion.md for the template",
        )

    model = SensorReading if sensor_family else OperationalReading
    table = "sensor_readings" if sensor_family else "operational_readings"
    SchemaCreate = SensorReadingCreate if sensor_family else OperationalReadingCreate
    main_fields = SENSOR_FIELDS if sensor_family else OPERATIONS_FIELDS
    opt_fields = SENSOR_OPTIONAL if sensor_family else ()

    rows_total = 0
    rows_skipped = 0
    errors: list[dict] = []

    # ── Parse all rows first ───────────────────────────────────────────────────
    pending: list[dict] = []
    for row in reader:
        rows_total += 1
        line = reader.line_num
        try:
            values: dict = {
                "facility_id": facility_id,
                "timestamp": _parse_timestamp(row["timestamp"]),
                "source": source,
            }
            for field in main_fields:
                if field in row and row[field].strip() != "":
                    values[field] = row[field]
            for field in opt_fields:
                if field in row and row[field].strip() != "":
                    values[field] = row[field]
            payload = SchemaCreate(**values)
        except (ValidationError, ValueError) as exc:
            errors.append({"row": line, "message": str(exc)})
            continue
        pending.append(payload.model_dump())

    # ── Bulk dedup: find (facility_id, timestamp, source) already in the DB ───
    if pending:
        keys = [(r["facility_id"], r["timestamp"], r["source"]) for r in pending]
        existing = set(
            db.execute(
                select(model.facility_id, model.timestamp, model.source).where(
                    tuple_(model.facility_id, model.timestamp, model.source).in_(keys)
                )
            ).all()
        )
        to_insert = [r for r in pending if (r["facility_id"], r["timestamp"], r["source"]) not in existing]
        rows_skipped += len(pending) - len(to_insert)
    else:
        to_insert = []

    # ── Batch insert in chunks ─────────────────────────────────────────────────
    rows_inserted = 0
    for i in range(0, len(to_insert), _BATCH_SIZE):
        batch = to_insert[i : i + _BATCH_SIZE]
        db.bulk_insert_mappings(model, batch)
        db.commit()
        rows_inserted += len(batch)

    return PilotIngestOut(
        facility_id=facility_id,
        source=source,
        table=table,
        rows_total=rows_total,
        rows_inserted=rows_inserted,
        rows_skipped=rows_skipped,
        errors=errors,
    )