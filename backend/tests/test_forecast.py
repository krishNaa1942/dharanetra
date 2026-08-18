import json
import math
from datetime import datetime, timedelta, timezone

import joblib
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import GradientBoostingRegressor

import app.services.forecast as forecast_module
from app.models import OperationalReading
from app.services.feature_monitor import input_drift_summary
from app.services.forecast import _feature_vector


def _write_legacy_artifacts(models_dir, model_version="gradient_boosting-v1") -> None:
    models_dir.mkdir(parents=True, exist_ok=True)
    features = [
        "hour_sin",
        "hour_cos",
        "day_of_week",
        "server_load",
        "ambient_temperature",
        "humidity",
        "cooling_load",
        "water_demand",
    ]
    seed = np.random.default_rng(0)
    X = seed.normal(size=(200, len(features)))
    y_demand = 500.0 + X[:, 3] * 10.0
    y_cooling = 70.0 + X[:, 6]
    models_to_dump = (
        ("demand_forecast_demand.joblib", y_demand),
        ("demand_forecast_cooling.joblib", y_cooling),
    )
    for name, y in models_to_dump:
        model = GradientBoostingRegressor(n_estimators=20, random_state=1)
        model.fit(X, y)
        joblib.dump(model, models_dir / name)
    metadata = {
        "model": "gradient_boosting",
        "model_version": model_version,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "cadence_minutes": 30,
        "features": features,
        "models": {
            "cooling": "demand_forecast_cooling.joblib",
            "demand": "demand_forecast_demand.joblib",
        },
        "metrics": {
            "water_demand": {"mae": 8.0, "rmse": 10.0, "r2": 0.9, "source": "curated_dataset"},
            "cooling_load": {"mae": 4.0, "rmse": 5.0, "r2": 0.9, "source": "curated_dataset"},
        },
        "feature_importance": [],
        "source": "curated_dataset",
    }
    (models_dir / "demand_metadata.json").write_text(json.dumps(metadata, indent=2))


def _seed_facility(client: TestClient, name: str) -> int:
    return client.post(
        "/api/facilities",
        json={"name": name, "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    ).json()["id"]


def _flat_ops(client: TestClient, facility_id: int, count: int, demand: float) -> None:
    base = datetime.now(timezone.utc) - timedelta(minutes=5 * (count - 1))
    for index in range(count):
        client.post(
            "/api/operations",
            json={
                "facility_id": facility_id,
                "timestamp": (base + timedelta(minutes=5 * index)).isoformat(),
                "server_load": 70.0,
                "cooling_load": 78.0,
                "water_demand": demand,
                "freshwater_intake": demand * 0.3,
                "stp_water_available": 70.0,
                "ambient_temperature": 30.0,
                "humidity": 55.0,
            },
        )


def test_feature_vector_builds_in_metadata_order() -> None:
    features = [
        "hour_sin",
        "hour_cos",
        "day_of_week",
        "server_load",
        "ambient_temperature",
        "humidity",
        "cooling_load",
        "water_demand",
    ]
    reading = OperationalReading(
        facility_id=1,
        timestamp=datetime.now(timezone.utc),
        server_load=72.0,
        cooling_load=76.0,
        water_demand=628.0,
        freshwater_intake=188.0,
        stp_water_available=70.0,
    )
    weather = {"temperature_2m": 33.5, "relative_humidity_2m": 48.0}
    now = datetime(2026, 8, 17, 12, 0, tzinfo=timezone.utc)
    vector = _feature_vector(reading, weather, now, features)
    assert len(vector) == len(features)
    values = dict(zip(features, vector))
    assert values["server_load"] == 72.0
    assert values["ambient_temperature"] == 33.5
    assert values["humidity"] == 48.0
    assert values["day_of_week"] == 0.0
    assert 0.0 < values["hour_sin"] < 1.0


def test_feature_vector_weather_fallback() -> None:
    features = [
        "hour_sin",
        "hour_cos",
        "day_of_week",
        "server_load",
        "ambient_temperature",
        "humidity",
        "cooling_load",
        "water_demand",
    ]
    reading = OperationalReading(
        facility_id=1,
        timestamp=datetime.now(timezone.utc),
        server_load=72.0,
        cooling_load=76.0,
        water_demand=628.0,
        freshwater_intake=188.0,
        stp_water_available=70.0,
    )
    vector = _feature_vector(reading, None, datetime(2026, 8, 17, 12, 0, tzinfo=timezone.utc), features)
    values = dict(zip(features, vector))
    assert values["ambient_temperature"] == 28.0
    assert values["humidity"] == 55.0


def test_forecast_endpoint_503_without_model(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(forecast_module, "MODEL_DIR", forecast_module.MODEL_DIR / "does-not-exist")
    monkeypatch.setattr(
        forecast_module,
        "_loaded",
        {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None},
    )
    facility = client.post(
        "/api/facilities",
        json={"name": "DC-TEST-FC", "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    ).json()
    client.post(
        "/api/operations",
        json={
            "facility_id": facility["id"],
            "server_load": 72.0,
            "cooling_load": 76.0,
            "water_demand": 628.0,
            "freshwater_intake": 188.0,
            "stp_water_available": 70.0,
        },
    )
    response = client.get(f"/api/forecast/demand?facility_id={facility['id']}")
    assert response.status_code == 503


def test_forecast_endpoint_409_without_data(client: TestClient) -> None:
    response = client.get("/api/forecast/demand?facility_id=424242")
    assert response.status_code == 409


def test_legacy_artifacts_still_serve(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    _write_legacy_artifacts(tmp_path)
    monkeypatch.setattr(forecast_module, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(
        forecast_module,
        "_loaded",
        {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None},
    )
    facility_id = _seed_facility(client, "DC-LEGACY")
    _flat_ops(client, facility_id, 60, 600.0)
    response = client.get(f"/api/forecast/demand?facility_id={facility_id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["forecast_horizon_minutes"] == 30
    assert payload["model_version"] == "gradient_boosting-v1"
    assert payload["intervals"] is None
    assert payload["horizons"] is None
    assert payload["predicted_water_demand"] > 0


def test_v2_serving_returns_intervals_and_horizons(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from app.database import SessionLocal
    from app.services.model_retrain import retrain

    monkeypatch.setattr(forecast_module, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(
        forecast_module,
        "_loaded",
        {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None},
    )
    monkeypatch.setattr(forecast_module, "fetch_current_weather", _no_weather)
    facility_id = _seed_facility(client, "DC-V2")
    base = datetime.now(timezone.utc) - timedelta(minutes=5 * 700)
    for index in range(720):
        ts = base + timedelta(minutes=5 * index)
        demand = 500.0 + 80.0 * math.sin(2.0 * math.pi * (index / 12.0) / 24.0)
        client.post(
            "/api/operations",
            json={
                "facility_id": facility_id,
                "timestamp": ts.isoformat(),
                "server_load": 70.0,
                "cooling_load": round(78.0 + 6.0 * math.sin(2.0 * math.pi * (index / 12.0) / 24.0), 1),
                "water_demand": round(demand, 1),
                "freshwater_intake": round(demand * 0.3, 1),
                "stp_water_available": 70.0,
                "ambient_temperature": 30.0,
                "humidity": 55.0,
            },
        )
    with SessionLocal() as db:
        retrain(db, models_dir=tmp_path)

    response = client.get(f"/api/forecast/demand?facility_id={facility_id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["schema_version"] == 2
    assert payload["intervals"]["water_demand_30"]["low"] <= payload["predicted_water_demand"]
    assert payload["predicted_water_demand"] <= payload["intervals"]["water_demand_30"]["high"]
    assert [entry["minutes"] for entry in payload["horizons"]] == [30, 60, 120]
    assert payload["feature_importance"]["water_demand"]
    assert payload["baseline_persistence"]["water_demand"]["30"]["mae"] > 0


async def _no_weather() -> None:
    return None


def test_input_drift_flags_shifted_features(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    stats = {
        "server_load": {"mean": 70.0, "std": 1.0},
        "cooling_load": {"mean": 78.0, "std": 1.0},
        "water_demand": {"mean": 500.0, "std": 5.0},
        "ambient_temperature": {"mean": 30.0, "std": 1.0},
        "humidity": {"mean": 55.0, "std": 1.0},
        "demand_lag_1": {"mean": 500.0, "std": 5.0},
        "demand_lag_6": {"mean": 500.0, "std": 5.0},
        "demand_roll_mean_6": {"mean": 500.0, "std": 5.0},
        "demand_roll_std_6": {"mean": 5.0, "std": 1.0},
        "demand_trend_6": {"mean": 0.0, "std": 5.0},
        "cooling_lag_1": {"mean": 78.0, "std": 1.0},
        "cooling_lag_6": {"mean": 78.0, "std": 1.0},
        "cooling_roll_mean_6": {"mean": 78.0, "std": 1.0},
        "ambient_x_cooling": {"mean": 2340.0, "std": 50.0},
    }
    models_dir = tmp_path / "drift-models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "demand_metadata.json").write_text(
        json.dumps({"schema_version": 2, "feature_stats": stats, "model_version": "test-v1"})
    )
    monkeypatch.setattr(forecast_module, "MODEL_DIR", models_dir)
    monkeypatch.setattr(
        forecast_module,
        "_loaded",
        {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None},
    )
    facility_id = _seed_facility(client, "DC-DRIFT-IN")
    _flat_ops(client, facility_id, 60, 900.0)
    from app.database import SessionLocal

    with SessionLocal() as db:
        summary = input_drift_summary(db, facility_id=facility_id)
    assert summary["status"] == "DRIFT"
    flagged_features = {item["feature"] for item in summary["flagged"]}
    assert "water_demand" in flagged_features


def test_input_drift_ok_when_features_match_training(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    stats = {
        "water_demand": {"mean": 500.0, "std": 5.0},
        "cooling_load": {"mean": 78.0, "std": 1.0},
        "server_load": {"mean": 70.0, "std": 1.0},
        "ambient_temperature": {"mean": 30.0, "std": 1.0},
        "humidity": {"mean": 55.0, "std": 1.0},
    }
    models_dir = tmp_path / "drift-ok-models"
    models_dir.mkdir(parents=True, exist_ok=True)
    (models_dir / "demand_metadata.json").write_text(
        json.dumps({"schema_version": 2, "feature_stats": stats, "model_version": "test-v1"})
    )
    monkeypatch.setattr(forecast_module, "MODEL_DIR", models_dir)
    monkeypatch.setattr(
        forecast_module,
        "_loaded",
        {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None},
    )
    facility_id = _seed_facility(client, "DC-DRIFT-OK")
    _flat_ops(client, facility_id, 60, 500.0)
    from app.database import SessionLocal

    with SessionLocal() as db:
        summary = input_drift_summary(db, facility_id=facility_id)
    assert summary["status"] == "OK"


def test_health_exposes_input_drift(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert "model_input_drift" in payload
    assert payload["model_input_drift"]["status"] in {"OK", "DRIFT", "UNMONITORED"}