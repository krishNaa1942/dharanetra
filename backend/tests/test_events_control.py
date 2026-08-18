from fastapi.testclient import TestClient


def test_event_roundtrip(client: TestClient) -> None:
    facility_id = client.post(
        "/api/facilities",
        json={"name": "DC-EVT-01", "location": "Hyderabad", "cooling_capacity_mw": 50.0},
    ).json()["id"]

    created = client.post(
        "/api/events",
        json={
            "facility_id": facility_id,
            "event_type": "BLOWDOWN",
            "volume": 63.0,
        },
    )
    assert created.status_code == 201
    assert created.json()["status"] == "COMPLETED"
    assert created.json()["timestamp"] is not None

    listing = client.get(f"/api/events?facility_id={facility_id}&limit=10")
    assert listing.status_code == 200
    events = listing.json()
    assert events[0]["event_type"] == "BLOWDOWN"
    assert events[0]["volume"] == 63.0


def test_simulator_control_roundtrip(client: TestClient) -> None:
    initial = client.get("/api/simulator/control?facility_id=1")
    assert initial.status_code == 200
    assert initial.json()["scenario"] == "NORMAL"

    updated = client.post(
        "/api/simulator/control", json={"facility_id": 1, "scenario": "LOW_STP_SUPPLY"}
    )
    assert updated.status_code == 200
    assert updated.json()["scenario"] == "LOW_STP_SUPPLY"

    persisted = client.get("/api/simulator/control?facility_id=1")
    assert persisted.json()["scenario"] == "LOW_STP_SUPPLY"


def test_simulator_control_rejects_unknown_scenario(client: TestClient) -> None:
    response = client.post(
        "/api/simulator/control", json={"facility_id": 1, "scenario": "NOT_A_SCENARIO"}
    )
    assert response.status_code == 422