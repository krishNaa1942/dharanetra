from fastapi.testclient import TestClient

from app.services.water_quality import UNSAFE, assess_water_quality


def _seed_facility(client: TestClient, name: str) -> int:
    return client.post(
        "/api/facilities",
        json={"name": name, "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    ).json()["id"]


def _post_sensor(client: TestClient, facility_id: int, tds: float, orp: float = 280.0) -> None:
    client.post(
        "/api/sensors",
        json={
            "facility_id": facility_id,
            "ph": 7.4,
            "tds": tds,
            "orp": orp,
            "conductivity": tds * 0.002,
            "temperature": 30.0,
            "flow_rate": 421.0,
            "blowdown_rate": 63.0,
        },
    )


def _post_operations(client: TestClient, facility_id: int, stp_share: float = 70.0) -> None:
    client.post(
        "/api/operations",
        json={
            "facility_id": facility_id,
            "server_load": 72.0,
            "cooling_load": 76.0,
            "water_demand": 628.0,
            "freshwater_intake": 628.0 * (1.0 - stp_share / 100.0),
            "stp_water_available": stp_share,
        },
    )


def _evaluate(client: TestClient, facility_id: int):
    return client.post("/api/water-quality/decision/evaluate", json={"facility_id": facility_id})


def test_get_decision_is_read_only(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-DEC-00")
    _post_sensor(client, facility_id, tds=850.0)
    _post_operations(client, facility_id)

    first = client.get(f"/api/water-quality/decision/current?facility_id={facility_id}")
    assert first.status_code == 200
    assert first.json()["decision"] == "REUSE"

    events = client.get(f"/api/events?facility_id={facility_id}&limit=10").json()
    assert events == []

    second = client.get(f"/api/water-quality/decision/current?facility_id={facility_id}")
    assert second.status_code == 200
    events = client.get(f"/api/events?facility_id={facility_id}&limit=10").json()
    assert events == []


def test_clean_water_evaluate_logs_reuse_event(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-DEC-01")
    _post_sensor(client, facility_id, tds=850.0)
    _post_operations(client, facility_id)

    response = _evaluate(client, facility_id)
    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "REUSE"
    assert body["water_quality_score"] >= 85.0
    assert 0.5 <= body["confidence"] <= 0.98

    events = client.get(f"/api/events?facility_id={facility_id}&limit=10").json()
    assert [event["event_type"] for event in events] == ["WATER_REUSED"]


def test_unsafe_water_evaluate_logs_block_event(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-DEC-02")
    _post_sensor(client, facility_id, tds=2100.0, orp=210.0)
    _post_operations(client, facility_id)

    response = _evaluate(client, facility_id)
    assert response.status_code == 200
    body = response.json()
    assert body["decision"] == "BLOCK"
    assert "threshold" in body["reason"]

    events = client.get(f"/api/events?facility_id={facility_id}&limit=10").json()
    assert [event["event_type"] for event in events] == ["DISCHARGE"]


def test_mid_quality_evaluate_logs_ro_event(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-DEC-03")
    _post_sensor(client, facility_id, tds=1350.0, orp=250.0)
    _post_operations(client, facility_id)

    response = _evaluate(client, facility_id)
    assert response.status_code == 200
    assert response.json()["decision"] == "RO"

    events = client.get(f"/api/events?facility_id={facility_id}&limit=10").json()
    assert [event["event_type"] for event in events] == ["RO_TREATMENT"]


def test_get_decision_requires_sensor_data(client: TestClient) -> None:
    response = client.get("/api/water-quality/decision/current?facility_id=99999")
    assert response.status_code == 409


def test_evaluate_is_idempotent_with_request_id(client: TestClient) -> None:
    facility_id = _seed_facility(client, "DC-DEC-04")
    _post_sensor(client, facility_id, tds=850.0)
    _post_operations(client, facility_id)

    body = {"facility_id": facility_id, "request_id": "client-run-001"}
    first = client.post("/api/water-quality/decision/evaluate", json=body)
    second = client.post("/api/water-quality/decision/evaluate", json=body)

    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["decision"] == second.json()["decision"]
    assert first.json()["timestamp"] == second.json()["timestamp"]

    events = client.get(f"/api/events?facility_id={facility_id}&limit=10").json()
    assert len(events) == 1


def test_evaluate_requires_sensor_data(client: TestClient) -> None:
    response = _evaluate(client, 99999)
    assert response.status_code == 409


def test_assessment_band_agrees_with_service() -> None:
    assessment = assess_water_quality(ph=7.2, tds=2100.0, orp=210.0, conductivity=4.2, temperature=30.0)
    assert assessment.band == UNSAFE