from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.models import OperationalReading, SensorReading
from app.services.mqtt_handlers import (
    process_operations_message,
    process_sensor_message,
)

SENSOR_PAYLOAD = {
    "ph": 7.32,
    "tds": 840.0,
    "orp": 278.0,
    "conductivity": 1.68,
    "temperature": 29.4,
    "flow_rate": 421.0,
    "blowdown_rate": 63.0,
}

OPERATIONS_PAYLOAD = {
    "server_load": 72.0,
    "cooling_load": 76.0,
    "water_demand": 628.0,
    "freshwater_intake": 188.0,
    "stp_water_available": 70.0,
}

SENSOR_CSV = """timestamp,ph,tds,orp,conductivity,temperature,flow_rate,blowdown_rate
2026-08-10T00:00:00,7.32,840.0,278.0,1.68,29.4,421.0,63.0
2026-08-10T00:05:00,7.31,841.0,279.0,1.69,29.5,422.0,64.0
"""

OPERATIONS_CSV = (
    "timestamp,server_load,cooling_load,water_demand,freshwater_intake,"
    "stp_water_available,ambient_temperature,humidity\n"
    "2026-08-10T00:00:00,72.0,76.0,628.0,188.0,70.0,31.2,55.0\n"
    "2026-08-10T00:05:00,73.0,77.0,629.0,189.0,71.0,31.3,56.0\n"
)


def _facility(client: TestClient, name: str = "DC-PILOT-01") -> int:
    return client.post(
        "/api/facilities",
        json={"name": name, "location": "Hyderabad", "cooling_capacity_mw": 50.0},
    ).json()["id"]


def _post_csv(client: TestClient, facility_id: int, csv_text: str, source: str = "metered") -> dict:
    return client.post(
        "/api/ingest/pilot",
        data={"facility_id": str(facility_id), "source": source},
        files={"file": ("pilot.csv", csv_text, "text/csv")},
    )


def test_pilot_sensor_csv_ingest(client: TestClient) -> None:
    facility_id = _facility(client)
    response = _post_csv(client, facility_id, SENSOR_CSV)
    assert response.status_code == 200
    summary = response.json()
    assert summary["table"] == "sensor_readings"
    assert summary["source"] == "metered"
    assert summary["rows_total"] == 2
    assert summary["rows_inserted"] == 2
    assert summary["errors"] == []

    with SessionLocal() as db:
        row = db.scalars(
            select(SensorReading)
            .where(
                SensorReading.facility_id == facility_id,
                SensorReading.source == "metered",
            )
            .limit(1)
        ).first()
        assert row is not None
        assert row.tds == 840.0


def test_pilot_csv_replay_is_idempotent(client: TestClient) -> None:
    facility_id = _facility(client, "DC-PILOT-02")
    first = _post_csv(client, facility_id, SENSOR_CSV)
    assert first.json()["rows_inserted"] == 2

    replay = _post_csv(client, facility_id, SENSOR_CSV)
    assert replay.status_code == 200
    assert replay.json()["rows_inserted"] == 0
    assert replay.json()["rows_skipped"] == 2


def test_pilot_operations_csv_ingest(client: TestClient) -> None:
    facility_id = _facility(client, "DC-PILOT-03")
    response = _post_csv(client, facility_id, OPERATIONS_CSV)
    assert response.status_code == 200
    summary = response.json()
    assert summary["table"] == "operational_readings"
    assert summary["rows_inserted"] == 2

    with SessionLocal() as db:
        row = db.scalars(
            select(OperationalReading)
            .where(
                OperationalReading.facility_id == facility_id,
                OperationalReading.source == "metered",
            )
            .limit(1)
        ).first()
        assert row is not None
        assert row.water_demand == 628.0


def test_pilot_csv_bad_row_reported_others_inserted(client: TestClient) -> None:
    facility_id = _facility(client, "DC-PILOT-04")
    csv_text = SENSOR_CSV.replace("2026-08-10T00:05:00", "not-a-timestamp")
    response = _post_csv(client, facility_id, csv_text)
    assert response.status_code == 200
    summary = response.json()
    assert summary["rows_inserted"] == 1
    assert summary["rows_skipped"] == 0
    assert len(summary["errors"]) == 1
    assert "timestamp" in summary["errors"][0]["message"]


def test_pilot_csv_mixed_columns_rejected(client: TestClient) -> None:
    facility_id = _facility(client, "DC-PILOT-05")
    csv_text = "timestamp,ph,tds,server_load\n2026-08-10T00:00:00,7.3,840.0,72.0\n"
    response = _post_csv(client, facility_id, csv_text)
    assert response.status_code == 422


def test_pilot_csv_missing_columns_rejected(client: TestClient) -> None:
    facility_id = _facility(client, "DC-PILOT-06")
    response = _post_csv(client, facility_id, "timestamp,ph\n2026-08-10T00:00:00,7.3\n")
    assert response.status_code == 422


def test_pilot_unknown_facility_404(client: TestClient) -> None:
    response = _post_csv(client, 99999, SENSOR_CSV)
    assert response.status_code == 404


def test_pilot_simulated_source_allowed(client: TestClient) -> None:
    facility_id = _facility(client, "DC-PILOT-07")
    response = _post_csv(client, facility_id, SENSOR_CSV, source="simulated")
    assert response.status_code == 200
    assert response.json()["source"] == "simulated"


def test_pilot_invalid_source_rejected(client: TestClient) -> None:
    facility_id = _facility(client, "DC-PILOT-08")
    response = _post_csv(client, facility_id, SENSOR_CSV, source="guessed")
    assert response.status_code == 422


def test_mqtt_ingest_writes_metered_provenance() -> None:
    with SessionLocal() as db:
        sensor = process_sensor_message(db, "DC-MQTT-PROV", dict(SENSOR_PAYLOAD))
        ops = process_operations_message(db, "DC-MQTT-PROV", dict(OPERATIONS_PAYLOAD))
        assert db.get(SensorReading, sensor.id).source == "metered"
        assert db.get(OperationalReading, ops.id).source == "metered"


def test_rest_ingest_defaults_to_simulated(client: TestClient) -> None:
    facility_id = _facility(client, "DC-REST-PROV")
    sensor = {
        "facility_id": facility_id,
        "ph": 7.32,
        "tds": 840.0,
        "orp": 278.0,
        "conductivity": 1.68,
        "temperature": 29.4,
        "flow_rate": 421.0,
        "blowdown_rate": 63.0,
    }
    created = client.post("/api/sensors", json=sensor)
    assert created.status_code == 201
    assert created.json()["source"] == "simulated"