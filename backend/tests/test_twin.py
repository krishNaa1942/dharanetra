import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Facility, OperationalReading, SensorReading
from app.services.twin import compute_twin_state


def _seed(
    tds: float = 600.0,
    blowdown: float = 25.0,
    demand: float = 600.0,
    stp: float = 80.0,
    intake: float = 150.0,
    load: float = 85.0,
    sensor_age_s: float = 30.0,
    ops_age_s: float = 30.0,
    sensor_count: int = 1,
) -> int:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        facility = Facility(
            name=f"TWN-{uuid.uuid4().hex[:8]}", location="Test", cooling_capacity_mw=100.0
        )
        db.add(facility)
        db.flush()
        db.add(
            OperationalReading(
                facility_id=facility.id,
                timestamp=now - timedelta(seconds=ops_age_s),
                server_load=60.0,
                cooling_load=load,
                water_demand=demand,
                freshwater_intake=intake,
                stp_water_available=stp,
                ambient_temperature=28.0,
                humidity=55.0,
            )
        )
        for index in range(sensor_count):
            db.add(
                SensorReading(
                    facility_id=facility.id,
                    timestamp=now - timedelta(seconds=ops_age_s) - timedelta(minutes=index),
                    ph=7.4,
                    tds=tds + 10.0 * (sensor_count - 1 - index),
                    orp=150.0,
                    conductivity=900.0,
                    temperature=30.0,
                    flow_rate=500.0,
                    blowdown_rate=blowdown + 1.0 * index,
                )
            )
        db.commit()
        return facility.id


# R = 30 * 100 * 0.85 = 2550 L/min; E = 14.28; D = 1.275; B = 25
# cycles = (14.28 + 26.275) / 26.275 = 1.543; equilibrium = 386 ppm
# tau = 25000 / 26.275 = 951 min


def test_twin_insufficient_data_when_no_readings(client) -> None:
    with SessionLocal() as db:
        db.add(Facility(name="TWN-EMPTY", location="Test", cooling_capacity_mw=100.0))
        db.commit()
        facility_id = db.scalars(
            select(Facility).where(Facility.name == "TWN-EMPTY")
        ).one().id
    with SessionLocal() as db:
        state = compute_twin_state(db, facility_id)
    assert state["status"] == "INSUFFICIENT_DATA"
    assert state["tds"]["status"] == "INSUFFICIENT"
    assert state["flows"] is None
    assert state["model"]["name"] == "mass_balance_v1"


def test_twin_mass_balance_math(client) -> None:
    facility_id = _seed()
    with SessionLocal() as db:
        state = compute_twin_state(db, facility_id)
    assert state["status"] == "OK"
    flows = state["flows"]
    assert flows["reclaimed_lpm"] == 480.0
    assert flows["makeup_lpm"] == 120.0
    assert flows["evaporation_lpm"] == 14.3
    assert flows["drift_lpm"] == 1.28
    assert flows["blowdown_lpm"] == 25.0
    assert state["cycles"] == 1.54
    assert abs(state["tds"]["equilibrium"] - 386.0) <= 1.0
    assert state["tds"]["tau_minutes"] == 951
    assert abs(state["tds"]["trajectory"]["30"] - 593.4) <= 0.5
    assert state["tds"]["trajectory"]["30"] < state["tds"]["measured_latest"]
    assert state["tds"]["status"] == "RISING"
    assert state["tanks"]["reclaimed_buffer_pct"] == 80.0
    assert state["tanks"]["blowdown_utilization_pct"] == 12.0
    assert state["water_balance"]["status"] == "ADEQUATE"
    assert state["facility_scale"]["recirculation_lpm"] == 2550.0
    assert state["facility_scale"]["system_volume_l"] == 25000.0


def test_twin_tds_balance_states(client) -> None:
    now = datetime.now(timezone.utc)
    expected = {
        "TWN-BALANCED": (390.0, "IN_BALANCE"),
        "TWN-LOW": (350.0, "FALLING"),
        "TWN-HIGH": (700.0, "RISING"),
    }
    for name, (tds, wanted) in expected.items():
        with SessionLocal() as db:
            facility = Facility(name=name, location="Test", cooling_capacity_mw=100.0)
            db.add(facility)
            db.flush()
            db.add(
                SensorReading(
                    facility_id=facility.id,
                    timestamp=now - timedelta(seconds=30),
                    ph=7.4,
                    tds=tds,
                    orp=150.0,
                    conductivity=tds * 1.5,
                    temperature=30.0,
                    flow_rate=500.0,
                    blowdown_rate=25.0,
                )
            )
            db.add(
                OperationalReading(
                    facility_id=facility.id,
                    timestamp=now - timedelta(seconds=30),
                    server_load=60.0,
                    cooling_load=85.0,
                    water_demand=600.0,
                    freshwater_intake=150.0,
                    stp_water_available=80.0,
                    ambient_temperature=28.0,
                    humidity=55.0,
                )
            )
            db.commit()
            facility_id = facility.id
        with SessionLocal() as db:
            state = compute_twin_state(db, facility_id)
        assert state["tds"]["status"] == wanted, f"{name} (tds={tds})"


def test_twin_tds_slope_trend_detected(client) -> None:
    facility_id = _seed(tds=500.0, sensor_count=5)
    with SessionLocal() as db:
        state = compute_twin_state(db, facility_id)
    assert state["tds"]["slope_ppm_per_min"] >= 9.0
    assert state["tds"]["status"] == "RISING"


def test_twin_water_balance_shortfall_and_surplus(client) -> None:
    shortfall_id = _seed(demand=600.0, stp=30.0, intake=50.0)
    with SessionLocal() as db:
        shortfall = compute_twin_state(db, shortfall_id)
    assert shortfall["water_balance"]["status"] == "SHORTFALL"
    assert shortfall["water_balance"]["uncovered_lpm"] == 370.0
    assert shortfall["water_balance"]["makeup_required_lpm"] == 420.0

    surplus_id = _seed(demand=600.0, stp=30.0, intake=600.0)
    with SessionLocal() as db:
        surplus = compute_twin_state(db, surplus_id)
    assert surplus["water_balance"]["status"] == "SURPLUS"
    assert surplus["water_balance"]["uncovered_lpm"] == -180.0


def test_twin_degraded_when_readings_stale(client) -> None:
    facility_id = _seed(sensor_age_s=300.0, ops_age_s=300.0)
    with SessionLocal() as db:
        state = compute_twin_state(db, facility_id)
    assert state["status"] == "DEGRADED"
    assert state["freshness"]["sensor_seconds"] >= 280


def test_twin_endpoint_reachable(client) -> None:
    response = client.get("/api/twin?facility_id=1")
    assert response.status_code == 200
    payload = response.json()
    assert payload["model"]["name"] == "mass_balance_v1"
    assert "tds" in payload