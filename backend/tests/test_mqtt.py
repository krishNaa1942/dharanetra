from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Facility, OperationalReading, SensorReading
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


def test_sensor_handler_creates_facility_and_reading() -> None:
    with SessionLocal() as db:
        reading = process_sensor_message(db, "DC-MQTT-01", dict(SENSOR_PAYLOAD))
        row = db.get(SensorReading, reading.id)
        assert row is not None
        assert row.tds == 840.0
        assert row.facility.name == "DC-MQTT-01"


def test_operations_handler_creates_reading() -> None:
    with SessionLocal() as db:
        reading = process_operations_message(db, "DC-MQTT-01", dict(OPERATIONS_PAYLOAD))
        row = db.get(OperationalReading, reading.id)
        assert row is not None
        assert row.water_demand == 628.0


def test_facility_created_once_across_topics() -> None:
    with SessionLocal() as db:
        process_sensor_message(db, "DC-MQTT-02", dict(SENSOR_PAYLOAD))
        process_operations_message(db, "DC-MQTT-02", dict(OPERATIONS_PAYLOAD))
        count = db.scalar(select(func.count(Facility.id)).where(Facility.name == "DC-MQTT-02"))
        assert count == 1


def test_handler_invalid_payload_rejected() -> None:
    with SessionLocal() as db:
        try:
            process_sensor_message(db, "DC-MQTT-03", {"ph": "not-a-number"})
        except Exception:
            pass
        count = db.scalar(select(func.count(Facility.id)).where(Facility.name == "DC-MQTT-03"))
        assert count == 0


def test_topic_facility_name_parsing() -> None:
    from app.services.mqtt_subscriber import _facility_name_from_topic

    assert _facility_name_from_topic("dharanetra/DC-HYD-09/sensors") == "DC-HYD-09"