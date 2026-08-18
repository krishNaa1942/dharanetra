from fastapi.testclient import TestClient


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["database"] is True


def test_facility_roundtrip(client: TestClient) -> None:
    payload = {"name": "DC-HYD-01", "location": "Hyderabad", "cooling_capacity_mw": 100.0}
    response = client.post("/api/facilities", json=payload)
    assert response.status_code == 201
    facility = response.json()
    assert facility["name"] == "DC-HYD-01"

    duplicate = client.post("/api/facilities", json=payload)
    assert duplicate.status_code == 201
    assert duplicate.json()["id"] == facility["id"]

    listing = client.get("/api/facilities")
    assert listing.status_code == 200
    assert any(item["id"] == facility["id"] for item in listing.json())


def test_sensor_and_operations_ingestion(client: TestClient) -> None:
    facility = client.post(
        "/api/facilities",
        json={"name": "DC-HYD-02", "location": "Hyderabad", "cooling_capacity_mw": 50.0},
    ).json()

    sensor = {
        "facility_id": facility["id"],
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
    assert created.json()["timestamp"] is not None

    operations = {
        "facility_id": facility["id"],
        "server_load": 72.0,
        "cooling_load": 76.0,
        "water_demand": 628.0,
        "freshwater_intake": 188.0,
        "stp_water_available": 70.0,
    }
    created_ops = client.post("/api/operations", json=operations)
    assert created_ops.status_code == 201

    latest = client.get(f"/api/sensors/latest?facility_id={facility['id']}")
    assert latest.status_code == 200
    assert latest.json()["tds"] == 840.0

    history = client.get(f"/api/sensors/history?facility_id={facility['id']}&limit=10")
    assert history.status_code == 200
    assert len(history.json()) == 1

    latest_ops = client.get(f"/api/operations/latest?facility_id={facility['id']}")
    assert latest_ops.status_code == 200
    assert latest_ops.json()["water_demand"] == 628.0


def test_missing_reading_returns_404(client: TestClient) -> None:
    response = client.get("/api/sensors/latest?facility_id=99999")
    assert response.status_code == 404

    facility_response = client.get("/api/facilities/99999")
    assert facility_response.status_code == 404