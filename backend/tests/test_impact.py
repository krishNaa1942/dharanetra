from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient


def _post_ops(
    client: TestClient, facility_id: int, timestamp: str, demand: float, stp_share: float, load: float
) -> None:
    client.post(
        "/api/operations",
        json={
            "facility_id": facility_id,
            "timestamp": timestamp,
            "server_load": load,
            "cooling_load": 70.0,
            "water_demand": demand,
            "freshwater_intake": demand * (1.0 - stp_share / 100.0),
            "stp_water_available": stp_share,
        },
    )


def test_impact_metrics_aggregate_window(client: TestClient) -> None:
    facility_id = client.post(
        "/api/facilities",
        json={"name": "DC-IMP-01", "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    ).json()["id"]

    now = datetime(2026, 8, 17, 12, 0, tzinfo=timezone.utc)
    for index in range(5):
        timestamp = now + timedelta(minutes=30 * index)
        _post_ops(client, facility_id, timestamp.isoformat(), demand=600.0, stp_share=70.0, load=72.0)

    response = client.get(f"/api/metrics/impact?facility_id={facility_id}&hours=24")
    assert response.status_code == 200
    metrics = response.json()
    assert metrics["window_hours"] == 24
    assert metrics["water_volume_l"] == 5 * 600.0 * 30.0
    assert abs(metrics["reuse_rate_pct"] - 70.0) < 0.1
    assert abs(metrics["freshwater_reduction_pct"] - 70.0) < 0.1
    assert metrics["freshwater_volume_l"] == 5 * 180.0 * 30.0
    assert metrics["wue_total_l_per_kwh"] > 0.0
    assert metrics["wue_freshwater_l_per_kwh"] < metrics["wue_total_l_per_kwh"]
    assert metrics["it_energy_kwh"] > 0.0
    assert metrics["blowdown_volume_l"] == 0.0
    assert metrics["recovered_blowdown_l"] == 0.0
    assert metrics["recovery_assumption"] == 0.65


def test_impact_endpoint_error_without_data(client: TestClient) -> None:
    response = client.get("/api/metrics/impact?facility_id=99999&hours=24")
    assert response.status_code == 409


def test_baseline_endpoint(client: TestClient, monkeypatch) -> None:
    import app.api.impact as impact_module

    original = impact_module.BASELINE_FILE
    monkeypatch.setattr(impact_module, "BASELINE_FILE", original / "missing.json")
    missing = client.get("/api/metrics/baseline")
    assert missing.status_code == 404

    monkeypatch.setattr(impact_module, "BASELINE_FILE", original)
    present = client.get("/api/metrics/baseline")
    assert present.status_code == 200
    assert present.json()["rows"] > 0