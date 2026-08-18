from datetime import datetime, timedelta, timezone
from math import exp

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.models import OperationalReading, SensorReading, TwinCalibration
from app.services.twin_calibration import (
    CLOSURE_DEGRADED,
    CLOSURE_OK,
    compute_closure,
    fit_tds_tau,
    get_twin_parameters,
)
from app.services.twin_model import PARAMS

def _insert_series(
    facility_id: int,
    tds_values: list[float],
    blowdown: float = 60.0,
    cooling_load: float = 80.0,
    step_minutes: int = 5,
    source: str = "metered",
) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        for i, tds in enumerate(tds_values):
            ts = now - timedelta(minutes=(len(tds_values) - 1 - i) * step_minutes)
            db.add(
                SensorReading(
                    facility_id=facility_id,
                    timestamp=ts,
                    source=source,
                    ph=7.4,
                    tds=tds,
                    orp=250.0,
                    conductivity=1.6,
                    temperature=31.0,
                    flow_rate=400.0,
                    blowdown_rate=blowdown,
                )
            )
            db.add(
                OperationalReading(
                    facility_id=facility_id,
                    timestamp=ts,
                    source=source,
                    server_load=72.0,
                    cooling_load=cooling_load,
                    water_demand=500.0,
                    freshwater_intake=150.0,
                    stp_water_available=70.0,
                )
            )
        db.commit()


def _facility(client: TestClient, name: str = "DC-CAL-01") -> int:
    return client.post(
        "/api/facilities",
        json={"name": name, "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    ).json()["id"]


def test_calibration_defaults_when_uncalibrated(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-DEF")
    response = client.get(f"/api/twin/calibration?facility_id={facility_id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "defaults"
    assert payload["parameters"]["recirculation_lpm_per_mw"] == PARAMS.recirculation_lpm_per_mw
    assert payload["parameters"]["tau_minutes"] is None
    assert payload["closure"]["status"] == "INSUFFICIENT_DATA"


def test_calibration_put_persists_and_affects_twin(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-PUT")
    response = client.put(
        f"/api/twin/calibration?facility_id={facility_id}",
        json={"recirculation_lpm_per_mw": 45.0, "tau_minutes": 90.0},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["source"] == "calibrated"
    assert payload["parameters"]["recirculation_lpm_per_mw"] == 45.0
    assert payload["parameters"]["tau_minutes"] == 90.0
    assert payload["updated_at"] is not None

    with SessionLocal() as db:
        row = db.scalars(
            select(TwinCalibration).where(TwinCalibration.facility_id == facility_id)
        ).first()
        assert row is not None
        assert row.recirculation_lpm_per_mw == 45.0

    state = client.get(f"/api/twin?facility_id={facility_id}").json()
    assert state["model"]["calibration"]["source"] == "calibrated"
    assert state["model"]["parameters"]["recirculation_lpm_per_mw"] == 45.0
    assert state["model"]["calibration"]["tau_minutes_override"] == 90.0


def test_calibration_put_requires_a_field(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-EMPTY")
    response = client.put(f"/api/twin/calibration?facility_id={facility_id}", json={})
    assert response.status_code == 422


def test_calibration_put_rejects_invalid_ranges(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-BAD")
    response = client.put(
        f"/api/twin/calibration?facility_id={facility_id}",
        json={"recirculation_lpm_per_mw": -5.0},
    )
    assert response.status_code == 422


def test_closure_ok_when_model_matches_plant(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-MATCH")
    with SessionLocal() as db:
        params, _ = get_twin_parameters(db, facility_id)
    capacity = 100.0
    load = 80.0
    blowdown = 60.0
    recirc = params.recirculation_lpm_per_mw * capacity * load / 100.0
    drift = recirc * params.drift_fraction
    loss = blowdown + drift
    cycles = (recirc * params.evaporation_fraction + loss) / loss
    equilibrium = cycles * params.makeup_tds_ppm
    tau = params.system_volume_l_per_mw * capacity / loss

    values = [equilibrium - 80.0]
    for i in range(1, 97):
        t = i * 5
        values.append(equilibrium + (values[0] - equilibrium) * exp(-t / tau))
    _insert_series(facility_id, values, blowdown=blowdown, cooling_load=load)

    with SessionLocal() as db:
        closure = compute_closure(db, facility_id, params)
    assert closure["status"] == CLOSURE_OK
    assert closure["error_pct"] < 1.0
    assert closure["samples"] == 97

    state = client.get(f"/api/twin?facility_id={facility_id}").json()
    assert state["status"] == "OK"
    assert state["closure"]["status"] == CLOSURE_OK


def test_closure_degraded_when_model_misses_plant(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-MISS")
    with SessionLocal() as db:
        params, _ = get_twin_parameters(db, facility_id)
    _insert_series(facility_id, [1400.0] * 97, blowdown=60.0, cooling_load=80.0)

    with SessionLocal() as db:
        closure = compute_closure(db, facility_id, params)
    assert closure["status"] == CLOSURE_DEGRADED
    assert closure["error_pct"] > 10.0

    state = client.get(f"/api/twin?facility_id={facility_id}").json()
    assert state["status"] == "DEGRADED"
    assert state["closure"]["status"] == CLOSURE_DEGRADED


def test_closure_insufficient_with_few_points(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-SHORT")
    _insert_series(facility_id, [1000.0])
    with SessionLocal() as db:
        params, _ = get_twin_parameters(db, facility_id)
        closure = compute_closure(db, facility_id, params)
    assert closure["status"] == "INSUFFICIENT_DATA"


def test_tau_fit_recovers_known_time_constant(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-TAU")
    with SessionLocal() as db:
        params, _ = get_twin_parameters(db, facility_id)
    capacity = 100.0
    load = 80.0
    blowdown = 60.0
    recirc = params.recirculation_lpm_per_mw * capacity * load / 100.0
    drift = recirc * params.drift_fraction
    loss = blowdown + drift
    cycles = (recirc * params.evaporation_fraction + loss) / loss
    equilibrium = cycles * params.makeup_tds_ppm
    true_tau = 120.0

    values = [equilibrium + 300.0]
    for i in range(1, 201):
        t = i * 5
        values.append(equilibrium + (values[0] - equilibrium) * exp(-t / true_tau))
    _insert_series(facility_id, values, blowdown=blowdown, cooling_load=load, step_minutes=5)

    with SessionLocal() as db:
        fit = fit_tds_tau(db, facility_id, params)
    assert fit is not None
    assert fit["r_squared"] > 0.99
    assert abs(fit["tau_minutes"] - true_tau) / true_tau < 0.05
    expected_volume = true_tau * loss
    assert abs(fit["system_volume_l"] - expected_volume) / expected_volume < 0.05


def test_tau_fit_none_without_disturbance(client: TestClient) -> None:
    facility_id = _facility(client, "DC-CAL-FLAT")
    with SessionLocal() as db:
        params, _ = get_twin_parameters(db, facility_id)
    _insert_series(facility_id, [1000.0] * 97)
    with SessionLocal() as db:
        assert fit_tds_tau(db, facility_id, params) is None


def __db():
    from app.database import SessionLocal as Local

    return Local()