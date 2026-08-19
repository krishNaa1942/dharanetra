"""Seed a demo database for the Vercel full-stack deployment.

Generates 7 days of 5-minute-cadence operational + sensor telemetry for two
facilities, plus forecast history (with prediction intervals), a decision
ledger, events, and model history — enough for every dashboard panel to
render meaningful, internally consistent numbers.

Usage (from the repo root):
    python backend/scripts/seed_demo.py
"""

import math
import os
import sys
from datetime import datetime, timedelta, timezone

os.environ["DATABASE_URL"] = "sqlite:///./dharanetra_demo.db"

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from alembic import command
from alembic.config import Config

from app.database import BACKEND_DIR, SessionLocal
from app.models import (
    Decision,
    DecisionType,
    EventStatus,
    EventType,
    Facility,
    Forecast,
    ModelVersion,
    OperationalReading,
    SensorReading,
    SimulatorControl,
    WaterEvent,
)

rng = np.random.default_rng(42)
NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)

FACILITIES = [
    {"name": "DC-HYD-01", "location": "Hyderabad", "cooling_capacity_mw": 100.0},
    {"name": "DC-PUN-02", "location": "Pune", "cooling_capacity_mw": 75.0},
]

MAKEUP_TDS = 250.0
CYCLES = 5.0
DRIFT_FRACTION = 0.0005
EVAPORATION_FRACTION = 0.0056
RECIRC_LPM_PER_MW = 30.0


def migrate() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")


def _tds_equilibrium(capacity_mw: float, cooling_load: float) -> float:
    recirc = RECIRC_LPM_PER_MW * capacity_mw * cooling_load / 100.0
    evaporation = recirc * EVAPORATION_FRACTION
    drift = recirc * DRIFT_FRACTION
    loss_total = (evaporation / (CYCLES - 1.0)) + drift
    cycles = (evaporation + loss_total) / loss_total
    return cycles * MAKEUP_TDS


def seed(db) -> None:
    facility_ids: dict[str, int] = {}
    for spec in FACILITIES:
        facility = db.query(Facility).filter(Facility.name == spec["name"]).first()
        if facility is None:
            facility = Facility(
                name=spec["name"],
                location=spec["location"],
                cooling_capacity_mw=spec["cooling_capacity_mw"],
            )
            db.add(facility)
            db.flush()
        facility_ids[spec["name"]] = facility.id
        if db.query(SimulatorControl).filter(SimulatorControl.facility_id == facility.id).first() is None:
            db.add(SimulatorControl(facility_id=facility.id, scenario="NORMAL"))
    db.commit()

    start = NOW - timedelta(days=7)
    minutes = 7 * 24 * 60
    steps = minutes // 5
    times = [start + timedelta(minutes=5 * i) for i in range(steps + 1)]

    for facility_name, fid in facility_ids.items():
        spec = next(item for item in FACILITIES if item["name"] == facility_name)
        capacity = spec["cooling_capacity_mw"]
        hours = [t.hour + t.minute / 60.0 for t in times]

        server_load = (
            55
            + 25 * np.sin(2 * math.pi * (np.asarray(hours) - 8) / 24)
            + rng.normal(0, 0.3, len(times))
        )
        server_load = np.clip(server_load, 30, 95)
        cooling_load = np.clip(0.85 * server_load + rng.normal(0, 0.2, len(times)), 30, 110)
        water_demand = np.clip(140 + 6.3 * cooling_load + rng.normal(0, 12, len(times)), 250, 900)
        stp_share = np.clip(
            68
            + 14 * np.sin(2 * math.pi * (np.asarray(hours) - 10) / 24)
            + rng.normal(0, 4, len(times)),
            35,
            95,
        )
        freshwater = water_demand * (1 - stp_share / 100.0) * (1 + rng.normal(0, 0.02, len(times)))
        ambient = (
            28
            + 6 * np.sin(2 * math.pi * (np.asarray(hours) - 14) / 24)
            + rng.normal(0, 1.5, len(times))
        )
        humidity = np.clip(
            62
            - 14 * np.sin(2 * math.pi * (np.asarray(hours) - 14) / 24)
            + rng.normal(0, 5, len(times)),
            25,
            95,
        )

        recirc = RECIRC_LPM_PER_MW * capacity * cooling_load / 100.0
        evaporation = recirc * EVAPORATION_FRACTION
        drift = recirc * DRIFT_FRACTION
        loss_total = (evaporation / (CYCLES - 1.0)) + drift
        blowdown = np.clip(loss_total - drift + rng.normal(0, 0.02, len(times)), 0.5, 60.0)

        loop_cycles = np.divide(
            evaporation + blowdown + drift,
            blowdown + drift,
            out=np.full(len(times), CYCLES),
            where=(blowdown + drift) > 0.05,
        )
        equilibrium = np.clip(loop_cycles * MAKEUP_TDS, 900, 1600)
        tds = np.clip(
            equilibrium
            * (1 + 0.004 * np.sin(2 * math.pi * np.asarray(hours) / 96) + rng.normal(0, 0.0002, len(times))),
            900,
            1600,
        )
        ph = np.clip(7.6 + rng.normal(0, 0.12, len(times)), 7.1, 8.1)
        orp = np.clip(
            278 + 8 * np.sin(2 * math.pi * np.asarray(hours) / 12) + rng.normal(0, 6, len(times)),
            240,
            320,
        )
        conductivity = 1.4 + tds / 1400.0 + rng.normal(0, 0.05, len(times))
        temperature = np.clip(30 + 0.16 * cooling_load + rng.normal(0, 1, len(times)), 28, 46)
        flow_rate = water_demand * (1 + rng.normal(0, 0.01, len(times)))
        calcium_hardness_mgl = np.clip(
            190 + 0.02 * tds + rng.normal(0, 15, len(times)), 120, 320
        )
        alkalinity_mgl = np.clip(95 + 0.01 * tds + rng.normal(0, 10, len(times)), 70, 180)

        ops = []
        sensors = []
        for i, ts in enumerate(times):
            ops.append(
                OperationalReading(
                    facility_id=fid,
                    timestamp=ts,
                    source="simulated",
                    server_load=round(float(server_load[i]), 1),
                    cooling_load=round(float(cooling_load[i]), 1),
                    water_demand=round(float(water_demand[i]), 1),
                    freshwater_intake=round(float(freshwater[i]), 1),
                    stp_water_available=round(float(stp_share[i]), 1),
                    ambient_temperature=round(float(ambient[i]), 1),
                    humidity=round(float(humidity[i]), 1),
                )
            )
            sensors.append(
                SensorReading(
                    facility_id=fid,
                    timestamp=ts,
                    source="simulated",
                    ph=round(float(ph[i]), 2),
                    tds=round(float(tds[i]), 0),
                    orp=round(float(orp[i]), 0),
                    conductivity=round(float(conductivity[i]), 2),
                    temperature=round(float(temperature[i]), 1),
                    flow_rate=round(float(flow_rate[i]), 1),
                    blowdown_rate=round(float(blowdown[i]), 2),
                    calcium_hardness_mgl=round(float(calcium_hardness_mgl[i]), 1),
                    alkalinity_mgl=round(float(alkalinity_mgl[i]), 1),
                )
            )
        db.add_all(ops)
        db.add_all(sensors)
        db.commit()

        # Forecast history: every 30 min over the last 48 h, predicting +30 min.
        forecasts = []
        for k in range(1, 97):
            fts = NOW - timedelta(minutes=30 * k)
            actual_idx = round((fts - start).total_seconds() / 300.0) + 6
            if not (0 <= actual_idx < len(times)):
                continue
            actual = water_demand[actual_idx]
            pred = actual * (1 + rng.normal(0, 0.02))
            width = pred * 0.045
            cooling_actual = cooling_load[actual_idx]
            cooling_pred = cooling_actual * (1 + rng.normal(0, 0.01))
            forecasts.append(
                Forecast(
                    facility_id=fid,
                    timestamp=fts,
                    forecast_horizon_minutes=30,
                    predicted_cooling_load=round(float(cooling_pred), 1),
                    predicted_water_demand=round(float(pred), 1),
                    predicted_water_demand_low=round(float(max(0, pred - width)), 1),
                    predicted_water_demand_high=round(float(pred + width), 1),
                    predicted_blowdown=round(float(pred * 0.135), 1),
                    model_version="gradient_boosting_quantile-v3",
                )
            )
        db.add_all(forecasts)
        db.commit()

        # Decision + event ledger over the last 24 h.
        decisions = []
        for k in range(12):
            dts = NOW - timedelta(hours=2 * k, minutes=17 * k % 40)
            flow = float(flow_rate[(steps - 12 * k) % steps]) if steps else 500.0
            if k == 6:
                decisions.append(
                    Decision(
                        facility_id=fid,
                        timestamp=dts,
                        water_quality_score=68.4,
                        decision=DecisionType.RO,
                        reason=(
                            "Water quality score 68.4 is below reuse threshold. "
                            "Route to RO treatment before reuse."
                        ),
                        confidence=0.76,
                    )
                )
                db.add(WaterEvent(
                    facility_id=fid, event_type=EventType.RO_TREATMENT,
                    timestamp=dts, volume=round(flow * 60.0, 1), status=EventStatus.COMPLETED,
                ))
            else:
                decisions.append(
                    Decision(
                        facility_id=fid,
                        timestamp=dts,
                        water_quality_score=round(float(rng.uniform(87, 92)), 1),
                        decision=DecisionType.REUSE,
                        reason=(
                            "Water quality score within reuse thresholds. "
                            "Reclaimed supply available; recommend REUSE."
                        ),
                        confidence=round(float(rng.uniform(0.82, 0.9)), 2),
                    )
                )
                db.add(WaterEvent(
                    facility_id=fid, event_type=EventType.WATER_REUSED,
                    timestamp=dts, volume=round(flow * 60.0, 1), status=EventStatus.COMPLETED,
                ))
        db.add_all(decisions)
        db.commit()

    db.add(
        ModelVersion(
            model_version="gradient_boosting_quantile-v3",
            trained_at=NOW - timedelta(days=2),
            train_rows=529,
            test_rows=52,
            demand_mae=6.88,
            demand_rmse=26.05,
            demand_r2=0.7686,
            cooling_mae=0.15,
            cooling_rmse=0.52,
            cooling_r2=0.9813,
            promoted=True,
            reason="demand MAE 6.88 vs persistence 22.02 (68.8% better, min 3.0%)",
        )
    )
    db.commit()


def main() -> None:
    db_path = BACKEND_DIR / "dharanetra_demo.db"
    if db_path.exists():
        db_path.unlink()
    migrate()
    with SessionLocal() as db:
        seed(db)
    size_mb = db_path.stat().st_size / (1024 * 1024)
    print(f"Seeded demo database -> {db_path} ({size_mb:.1f} MB)")


if __name__ == "__main__":
    main()