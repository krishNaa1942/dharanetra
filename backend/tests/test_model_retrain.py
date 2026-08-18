import math
from collections import Counter
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

import app.services.model_retrain as retrain_module
from app.database import SessionLocal
from app.models import ModelVersion, OperationalReading
from app.services.features import synthetic_series_frame, target_column
from app.services.model_retrain import (
    MIN_TRAIN_GRID_ROWS,
    RetrainUnavailable,
    build_training_frame,
    promotion_decision,
    retrain,
    train_models,
)

TRAIN_WINDOW_OVERRIDE = 24 * 30


def _seed_facility(client: TestClient, name: str, cooling_capacity_mw: float = 100.0) -> int:
    return client.post(
        "/api/facilities",
        json={"name": name, "location": "Hyderabad", "cooling_capacity_mw": cooling_capacity_mw},
    ).json()["id"]


def _insert_ops(
    client: TestClient, facility_id: int, count: int, with_weather: bool, start_minutes_ago: int = 0
) -> None:
    base = datetime.now(timezone.utc) - timedelta(minutes=start_minutes_ago)
    for index in range(count):
        ts = base - timedelta(minutes=5 * index)
        hour = index / 12.0
        ambient = 30.0 + 4.0 * math.sin(2.0 * math.pi * hour / 24.0)
        demand = 500.0 + 80.0 * math.sin(2.0 * math.pi * hour / 24.0)
        client.post(
            "/api/operations",
            json={
                "facility_id": facility_id,
                "timestamp": ts.isoformat(),
                "server_load": 70.0,
                "cooling_load": round(78.0 + 6.0 * math.sin(2.0 * math.pi * hour / 24.0), 1),
                "water_demand": round(demand, 1),
                "freshwater_intake": round(demand * 0.3, 1),
                "stp_water_available": 70.0,
                **({"ambient_temperature": round(ambient, 2), "humidity": 55.0} if with_weather else {}),
            },
        )


def test_models_overview_returns_shape(client: TestClient) -> None:
    response = client.get("/api/models")
    assert response.status_code == 200
    overview = response.json()
    assert "current" in overview
    assert "history" in overview
    if overview["current"]:
        assert "feature_importance" in overview["current"]
        assert "horizons" in overview["current"]


def test_retrain_endpoint_409_without_ambient_rows(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-ML-00")
    _insert_ops(client, facility_id, MIN_TRAIN_GRID_ROWS + 20, with_weather=False)
    with SessionLocal() as db:
        with pytest.raises(RetrainUnavailable):
            retrain(db, facility_id=facility_id)


def test_grid_targets_are_exact_30_minutes(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-ML-01")
    _insert_ops(client, facility_id, MIN_TRAIN_GRID_ROWS + 60, with_weather=True)

    with SessionLocal() as db:
        df, _ = build_training_frame(db)

    df = df[df["facility_id"] == float(facility_id)]
    assert len(df) >= MIN_TRAIN_GRID_ROWS
    deltas = (df["water_demand"] - df["water_demand_next_30"]).dropna()
    assert 6.0 < deltas.abs().max() < 14.0
    assert 0.0 <= deltas.abs().min() <= 1.0
    assert df["water_demand_next_30"].notna().sum() == len(df) - 6
    assert {"hour_sin", "hour_cos", "day_of_week", "ambient_x_cooling",
            "demand_roll_mean_6", "demand_trend_6"}.issubset(df.columns)
    assert {"facility_id", "water_demand", "cooling_load"}.issubset(df.columns)


def test_grid_aggregates_high_frequency_readings(client: TestClient) -> None:
    import pandas as pd

    from app.services.features import _facility_grid

    facility_id = _seed_facility(client, "DC-ML-01B")
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    bucket_start = now - timedelta(seconds=60 * (now.minute % 5))
    for index in range(60):
        client.post(
            "/api/operations",
            json={
                "facility_id": facility_id,
                "timestamp": (bucket_start + timedelta(seconds=299 - 5 * index)).isoformat(),
                "server_load": 70.0,
                "cooling_load": 78.0,
                "water_demand": 500.0 + float(index % 6),
                "freshwater_intake": 150.0,
                "stp_water_available": 70.0,
                "ambient_temperature": 30.0,
                "humidity": 55.0,
            },
        )
    with SessionLocal() as db:
        rows = list(
            db.scalars(
                select(OperationalReading).where(OperationalReading.facility_id == facility_id)
            )
        )
    frame = pd.DataFrame(
        [
            {
                "timestamp": row.timestamp,
                "server_load": row.server_load,
                "cooling_load": row.cooling_load,
                "water_demand": row.water_demand,
                "freshwater_intake": row.freshwater_intake,
                "stp_water_available": row.stp_water_available,
                "ambient_temperature": row.ambient_temperature,
                "humidity": row.humidity,
            }
            for row in rows
        ]
    )
    grid = _facility_grid(frame)
    assert len(grid) == 1
    assert abs(grid.iloc[0]["water_demand"] - (500.0 + 2.5)) < 0.01


def test_extraction_excludes_cross_facility_lags(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-ML-02")
    other = _seed_facility(client, "DC-ML-02B")
    _insert_ops(client, facility_id, MIN_TRAIN_GRID_ROWS, with_weather=True)
    _insert_ops(client, other, MIN_TRAIN_GRID_ROWS, with_weather=True)

    with SessionLocal() as db:
        total, _ = build_training_frame(db)
        single, _ = build_training_frame(db, facility_id=facility_id)
        other_single, _ = build_training_frame(db, facility_id=other)
        per_facility = Counter(
            row[0]
            for row in db.execute(
                select(OperationalReading.facility_id).where(
                    OperationalReading.ambient_temperature.is_not(None),
                    OperationalReading.humidity.is_not(None),
                )
            ).all()
        )
    assert len(single) == MIN_TRAIN_GRID_ROWS - 6
    assert len(other_single) == MIN_TRAIN_GRID_ROWS - 6
    isolated = {
        fid: count
        for fid, count in per_facility.items()
        if fid in {facility_id, other}
    }
    within_pool = total[total["facility_id"].isin([float(facility_id), float(other)])]
    assert len(within_pool) == sum(count - 6 for count in isolated.values())


def test_promotion_decision_math() -> None:
    current = {"water_demand": {30: {"mae": 15.0}}}
    baseline = {"water_demand": {30: {"mae": 20.0}}}
    assert promotion_decision({"water_demand": {30: {"mae": 10.0}}}, baseline, current, True)[0]
    assert not promotion_decision({"water_demand": {30: {"mae": 14.8}}}, baseline, current, True)[0]
    assert not promotion_decision({"water_demand": {30: {"mae": 1.0}}}, baseline, current, False)[0]
    assert promotion_decision({"water_demand": {30: {"mae": 5.0}}}, baseline, None, True)[0]
    assert not promotion_decision({"water_demand": {30: {"mae": 25.0}}}, baseline, None, True)[0]


def test_promotion_decision_legacy_serving_compares_to_persistence() -> None:
    baseline = {"water_demand": {30: {"mae": 20.0}}}
    promoted, reason = promotion_decision(
        {"water_demand": {30: {"mae": 5.0}}}, baseline, {"water_demand": {30: {"mae": 0.06}}}, True, False
    )
    assert promoted
    assert "persistence" in reason
    kept, reason = promotion_decision(
        {"water_demand": {30: {"mae": 19.5}}}, baseline, {"water_demand": {30: {"mae": 0.06}}}, True, False
    )
    assert not kept
    # legacy metadata's serving metrics are untrustworthy -> compare against persistence, not serving
    promoted, reason = promotion_decision(
        {"water_demand": {30: {"mae": 18.0}}}, baseline, {"water_demand": {30: {"mae": 0.06}}}, True, False
    )
    assert promoted
    assert f"{'persistence'}" in reason
    kept, _ = promotion_decision(
        {"water_demand": {30: {"mae": 5.0}}},
        {"water_demand": {30: {"mae": None}}},
        {"water_demand": {30: {"mae": 0.06}}},
        True,
        False,
    )
    assert not kept


def test_models_beat_persistence_on_synthetic_frame() -> None:
    frame = synthetic_series_frame(n_rows=700)
    result = train_models(frame)
    assert result["sanity_ok"]
    demand = result["metrics"]["water_demand"][30]
    persistence = result["persistence"]["water_demand"][30]
    assert demand["mae"] < persistence["mae"]
    assert target_column("blowdown_rate", 30) in frame.columns


def test_quantile_ordering_train_models() -> None:
    frame = synthetic_series_frame(n_rows=600)
    result = train_models(frame)
    features = [column for column in result["features"] if column in frame.columns]
    sample = frame[features].iloc[:200].to_numpy()
    point = result["models"][("water_demand", 30, "q50")].predict(sample)
    width = result["models"][("water_demand", 30, "width")].predict(sample)
    low = point - width
    high = point + width
    assert (low <= point).all()
    assert (point <= high).all()
    assert (low >= 0.0).all()

    next_30 = frame["water_demand_next_30"].iloc[:200].to_numpy()
    coverage = float(((low <= next_30) & (next_30 <= high)).mean())
    assert 0.5 <= coverage <= 0.95


def test_retrain_promotes_and_swaps_serving_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(retrain_module.forecast_service, "MODEL_DIR", tmp_path / "no-models-here")
    monkeypatch.setattr(
        retrain_module.forecast_service,
        "_loaded",
        {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None},
    )
    facility_id = _seed_facility(client, "DC-ML-03")
    _insert_ops(client, facility_id, 700, with_weather=True)

    with SessionLocal() as db:
        result = retrain(db, models_dir=tmp_path)

    assert result["promoted"]
    assert result["model_version"] == "gradient_boosting_quantile-v1"
    assert result["reason"] == "no serving model yet; first promotion"
    assert result["metrics"]["water_demand"][30]["mae"] < 2.0
    assert "water_demand" in result["persistence"]
    assert (tmp_path / "water_demand_q50_30.joblib").exists()
    assert (tmp_path / "water_demand_width_30.joblib").exists()
    assert (tmp_path / "water_demand_q50_60.joblib").exists()
    metadata = (tmp_path / "demand_metadata.json").read_text()
    assert "gradient_boosting_quantile-v1" in metadata
    assert '"schema_version": 2' in metadata
    assert "baseline_persistence" in metadata
    assert "feature_importance" in metadata
    assert retrain_module.forecast_service.current_model_version() is None

    with SessionLocal() as db:
        rows = list(db.scalars(select(ModelVersion)))
    assert any(
        row.model_version == "gradient_boosting_quantile-v1" and row.promoted
        for row in rows
    )


def test_retrain_gates_second_version_on_serving_improvement(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    monkeypatch.setattr(retrain_module.forecast_service, "MODEL_DIR", tmp_path)
    monkeypatch.setattr(
        retrain_module.forecast_service,
        "_loaded",
        {"metadata": None, "models": {}, "legacy_cooling": None, "legacy_demand": None},
    )
    facility_id = _seed_facility(client, "DC-ML-04")
    _insert_ops(client, facility_id, 700, with_weather=True)
    _insert_ops(client, facility_id, 60, with_weather=True, start_minutes_ago=700 * 5)

    with SessionLocal() as db:
        first = retrain(db, models_dir=tmp_path)
        second = retrain(db, models_dir=tmp_path)

    assert first["promoted"]
    assert second["promoted"] is False
    assert "serving version kept" in second["reason"]


def test_auto_retrain_drives_via_facility_accuracy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression test: the auto-retrain trigger must call accuracy per facility."""
    _seed_facility(client, "DC-ML-05")
    calls: list[int] = []

    def fake_accuracy(db, facility_id, hours=168, limit=500):
        calls.append(facility_id)
        return {
            "summary": {
                "water_demand": {"status": "DRIFT"},
                "cooling_load": {"status": "DRIFT"},
            }
        }

    def fake_retrain(db, *args, **kwargs):
        return {
            "model_version": "gradient_boosting_quantile-v1",
            "promoted": True,
            "reason": "test",
            "train_rows": 1,
            "test_rows": 1,
            "metrics": {"water_demand": {30: {"mae": 1.0, "rmse": 1.0, "r2": 0.9}}},
        }

    monkeypatch.setattr("app.services.verification.forecast_accuracy", fake_accuracy)
    monkeypatch.setattr(retrain_module, "retrain", fake_retrain)
    monkeypatch.setattr(retrain_module, "_trained_within_hours", lambda db, hours: False)

    with SessionLocal() as db:
        result = retrain_module.maybe_auto_retrain(db)

    assert calls == sorted(calls)
    assert 5 in calls
    assert result is not None
    assert result["promoted"]


def test_auto_retrain_respects_cooldown(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_facility(client, "DC-ML-06")

    def fake_drift(db, facility_id, hours=168, limit=500):
        return {"summary": {"water_demand": {"status": "DRIFT"}, "cooling_load": {"status": "OK"}}}

    monkeypatch.setattr("app.services.verification.forecast_accuracy", fake_drift)
    monkeypatch.setattr(retrain_module, "retrain", lambda *args, **kwargs: {"promoted": True})
    monkeypatch.setattr(retrain_module, "_trained_within_hours", lambda db, hours: True)

    with SessionLocal() as db:
        result = retrain_module.maybe_auto_retrain(db)

    assert result is not None
    assert result["skipped"] is True
    assert "cooldown" in result["reason"]


def test_auto_retrain_no_drift_no_fire(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _seed_facility(client, "DC-ML-07")

    def fake_ok(db, facility_id, hours=168, limit=500):
        return {"summary": {"water_demand": {"status": "OK"}, "cooling_load": {"status": "OK"}}}

    monkeypatch.setattr("app.services.verification.forecast_accuracy", fake_ok)
    monkeypatch.setattr(retrain_module, "retrain", lambda *args, **kwargs: {"promoted": True})

    with SessionLocal() as db:
        result = retrain_module.maybe_auto_retrain(db)

    assert result is None