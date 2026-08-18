from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models import OperationalReading, SensorReading
from app.services.retention import purge_expired


def _seed_facility(client: TestClient, name: str) -> int:
    return client.post(
        "/api/facilities",
        json={"name": name, "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    ).json()["id"]


def _insert_reading(model, facility_id: int, age_minutes: int, **values) -> None:
    with SessionLocal() as db:
        db.add(
            model(
                facility_id=facility_id,
                timestamp=datetime.now(timezone.utc) - timedelta(minutes=age_minutes),
                **values,
            )
        )
        db.commit()


def test_purge_removes_only_expired_rows(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-RET-01")
    _insert_reading(
        SensorReading,
        facility_id,
        age_minutes=24 * 60 * 400,
        ph=7.4,
        tds=800.0,
        orp=280.0,
        conductivity=1.6,
        temperature=30.0,
        flow_rate=500.0,
        blowdown_rate=75.0,
    )
    _insert_reading(
        SensorReading,
        facility_id,
        age_minutes=1,
        ph=7.4,
        tds=800.0,
        orp=280.0,
        conductivity=1.6,
        temperature=30.0,
        flow_rate=500.0,
        blowdown_rate=75.0,
    )
    _insert_reading(
        OperationalReading,
        facility_id,
        age_minutes=24 * 60 * 400,
        server_load=70.0,
        cooling_load=72.0,
        water_demand=600.0,
        freshwater_intake=180.0,
        stp_water_available=70.0,
    )

    with SessionLocal() as db:
        removed = purge_expired(db, days=90)

    assert removed == 2
    history = client.get(f"/api/sensors/history?facility_id={facility_id}&limit=10").json()
    assert len(history) == 1
    ops = client.get(f"/api/operations/history?facility_id={facility_id}&limit=10").json()
    assert ops == []


def test_purge_zero_when_nothing_expired(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-RET-02")
    _insert_reading(
        SensorReading,
        facility_id,
        age_minutes=10,
        ph=7.4,
        tds=800.0,
        orp=280.0,
        conductivity=1.6,
        temperature=30.0,
        flow_rate=500.0,
        blowdown_rate=75.0,
    )
    with SessionLocal() as db:
        assert purge_expired(db, days=90) == 0