from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.models import Forecast, OperationalReading
from app.services.verification import (
    DRIFT_THRESHOLD,
    MATCH_TOLERANCE_MINUTES,
    STATUS_DRIFT,
    STATUS_INSUFFICIENT,
    STATUS_OK,
    STATUS_UNMONITORED,
    forecast_accuracy,
)

HORIZON = 30


def _seed_facility(client: TestClient, name: str) -> int:
    return client.post(
        "/api/facilities",
        json={"name": name, "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    ).json()["id"]


def _insert_forecast(
    facility_id: int, minutes_ago: int, predicted_demand: float, predicted_cooling: float
) -> None:
    with SessionLocal() as db:
        db.add(
            Forecast(
                facility_id=facility_id,
                timestamp=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
                forecast_horizon_minutes=HORIZON,
                predicted_cooling_load=predicted_cooling,
                predicted_water_demand=predicted_demand,
                predicted_blowdown=predicted_demand * 0.135,
                model_version="test-v1",
            )
        )
        db.commit()


def _insert_reading(facility_id: int, minutes_ago: int, demand: float, cooling: float) -> None:
    with SessionLocal() as db:
        db.add(
            OperationalReading(
                facility_id=facility_id,
                timestamp=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
                server_load=72.0,
                cooling_load=cooling,
                water_demand=demand,
                freshwater_intake=demand * 0.3,
                stp_water_available=70.0,
            )
        )
        db.commit()


def test_accuracy_pairs_forecasts_with_readings_at_horizon(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-VRF-01")
    _insert_forecast(facility_id, minutes_ago=60, predicted_demand=500.0, predicted_cooling=80.0)
    _insert_reading(facility_id, minutes_ago=60 - HORIZON, demand=510.0, cooling=82.0)
    _insert_forecast(facility_id, minutes_ago=90, predicted_demand=400.0, predicted_cooling=70.0)
    _insert_reading(facility_id, minutes_ago=90 - HORIZON, demand=395.0, cooling=69.0)

    result = forecast_accuracy(SessionLocal(), facility_id)
    verified = result["verified"]

    assert len(verified) == 2
    assert verified[0]["predicted_water_demand"] == 400.0
    assert verified[0]["actual_water_demand"] == 395.0
    assert verified[0]["error_water_demand"] == -5.0
    assert verified[1]["predicted_water_demand"] == 500.0
    assert verified[1]["actual_cooling_load"] == 82.0

    demand = result["summary"]["water_demand"]
    assert demand["samples"] == 2
    assert demand["mae"] == 7.5
    assert demand["rmse"] == round((((5.0**2) + (10.0**2)) / 2) ** 0.5, 2)
    assert demand["status"] == STATUS_INSUFFICIENT


def test_accuracy_ignores_readings_outside_tolerance(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-VRF-02")
    _insert_forecast(facility_id, minutes_ago=60, predicted_demand=500.0, predicted_cooling=80.0)
    _insert_reading(
        facility_id,
        minutes_ago=60 - HORIZON - MATCH_TOLERANCE_MINUTES - 1,
        demand=999.0,
        cooling=99.0,
    )

    result = forecast_accuracy(SessionLocal(), facility_id)

    assert result["verified"] == []
    assert result["summary"]["water_demand"]["samples"] == 0


def test_accuracy_empty_facility(client: TestClient) -> None:
    result = forecast_accuracy(SessionLocal(), 424242)
    assert result["verified"] == []
    assert result["summary"]["water_demand"]["status"] == STATUS_UNMONITORED


def test_accuracy_drift_detection(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-VRF-03")
    prediction, actual = 500.0, 900.0
    error_mag = abs(actual - prediction)
    for offset in range(8):
        minutes_ago = 60 + offset * 10
        _insert_forecast(facility_id, minutes_ago, prediction, 80.0)
        _insert_reading(facility_id, minutes_ago - HORIZON, actual, 80.0)

    result = forecast_accuracy(SessionLocal(), facility_id)
    summary = result["summary"]["water_demand"]

    assert summary["samples"] == 8
    assert summary["status"] == STATUS_DRIFT
    assert summary["drift_ratio"] > DRIFT_THRESHOLD
    assert summary["mae"] == error_mag


def test_accuracy_ok_when_close_to_training(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-VRF-04")
    for offset in range(8):
        minutes_ago = 60 + offset * 10
        _insert_forecast(facility_id, minutes_ago, 500.0, 80.0)
        _insert_reading(facility_id, minutes_ago - HORIZON, 500.0, 80.0)

    result = forecast_accuracy(SessionLocal(), facility_id)
    summary = result["summary"]["water_demand"]

    assert summary["samples"] == 8
    assert summary["status"] == STATUS_OK
    assert summary["mae"] == 0.0


def test_accuracy_endpoint(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-VRF-05")
    _insert_forecast(facility_id, minutes_ago=60, predicted_demand=500.0, predicted_cooling=80.0)
    _insert_reading(facility_id, minutes_ago=60 - HORIZON, demand=510.0, cooling=82.0)

    response = client.get(f"/api/forecast/accuracy?facility_id={facility_id}&limit=10")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload["verified"]) == 1
    assert payload["verified"][0]["actual_water_demand"] == 510.0
    assert payload["summary"]["water_demand"]["mae"] == 10.0

    empty = client.get("/api/forecast/accuracy?facility_id=424242")
    assert empty.status_code == 200
    assert empty.json()["verified"] == []