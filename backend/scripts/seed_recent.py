"""
Fast-seed script: inject 2 hours of 5-minute-cadence data
into the LIVE dharanetra.db for facility 1, so the forecast
feature builder has enough recent rows to function immediately.

Run from the backend/ directory:
    source .venv/bin/activate
    python scripts/seed_recent.py
"""
import math
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import numpy as np
from sqlalchemy import text

from app.database import SessionLocal
from app.models import Facility, OperationalReading, SensorReading

NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)
SEED_HOURS = 4          # generate 4 h of history
STEP_MINUTES = 5        # 5-min cadence — matches the feature grid
FACILITY_ID = 1
SOURCE = "simulated"

rng = np.random.default_rng(7)


def _make_rows(fid: int, capacity_mw: float):
    steps = (SEED_HOURS * 60) // STEP_MINUTES
    times = [NOW - timedelta(minutes=STEP_MINUTES * i) for i in range(steps, -1, -1)]
    hours = [t.hour + t.minute / 60.0 for t in times]
    n = len(times)

    server_load  = np.clip(55 + 25 * np.sin(2 * math.pi * (np.array(hours) - 8) / 24) + rng.normal(0, 0.3, n), 30, 95)
    cooling_load = np.clip(0.85 * server_load + rng.normal(0, 0.2, n), 30, 110)
    water_demand = np.clip(140 + 6.3 * cooling_load + rng.normal(0, 12, n), 250, 900)
    stp_share    = np.clip(68 + 14 * np.sin(2 * math.pi * (np.array(hours) - 10) / 24) + rng.normal(0, 4, n), 35, 95)
    freshwater   = water_demand * (1 - stp_share / 100.0) * (1 + rng.normal(0, 0.02, n))
    ambient      = np.clip(28 + 6 * np.sin(2 * math.pi * (np.array(hours) - 14) / 24) + rng.normal(0, 1.5, n), 22, 45)
    humidity     = np.clip(62 - 14 * np.sin(2 * math.pi * (np.array(hours) - 14) / 24) + rng.normal(0, 5, n), 25, 95)

    recirc      = 30.0 * capacity_mw * cooling_load / 100.0
    evaporation = recirc * 0.0056
    drift       = recirc * 0.0005
    blowdown    = np.clip((evaporation / (5.0 - 1.0)) + rng.normal(0, 0.02, n), 0.5, 60.0)
    tds         = np.clip(1200 + 80 * np.sin(2 * math.pi * np.array(hours) / 96) + rng.normal(0, 20, n), 900, 1600)
    ph          = np.clip(7.6 + rng.normal(0, 0.12, n), 7.1, 8.1)
    orp         = np.clip(278 + 8 * np.sin(2 * math.pi * np.array(hours) / 12) + rng.normal(0, 6, n), 240, 320)
    conductivity = 1.4 + tds / 1400.0 + rng.normal(0, 0.05, n)
    temperature  = np.clip(30 + 0.16 * cooling_load + rng.normal(0, 1, n), 28, 46)
    flow_rate    = water_demand * (1 + rng.normal(0, 0.01, n))
    ca_hardness  = np.clip(190 + 0.02 * tds + rng.normal(0, 15, n), 120, 320)
    alkalinity   = np.clip(95 + 0.01 * tds + rng.normal(0, 10, n), 70, 180)

    ops, sensors = [], []
    for i, ts in enumerate(times):
        ts_naive = ts.replace(tzinfo=None)
        ops.append(OperationalReading(
            facility_id=fid, timestamp=ts_naive, source=SOURCE,
            server_load=round(float(server_load[i]), 1),
            cooling_load=round(float(cooling_load[i]), 1),
            water_demand=round(float(water_demand[i]), 1),
            freshwater_intake=round(float(freshwater[i]), 1),
            stp_water_available=round(float(stp_share[i]), 1),
            ambient_temperature=round(float(ambient[i]), 1),
            humidity=round(float(humidity[i]), 1),
        ))
        sensors.append(SensorReading(
            facility_id=fid, timestamp=ts_naive, source=SOURCE,
            ph=round(float(ph[i]), 2),
            tds=round(float(tds[i]), 0),
            orp=round(float(orp[i]), 0),
            conductivity=round(float(conductivity[i]), 2),
            temperature=round(float(temperature[i]), 1),
            flow_rate=round(float(flow_rate[i]), 1),
            blowdown_rate=round(float(blowdown[i]), 2),
            calcium_hardness_mgl=round(float(ca_hardness[i]), 1),
            alkalinity_mgl=round(float(alkalinity[i]), 1),
        ))
    return ops, sensors


def main():
    with SessionLocal() as db:
        facility = db.get(Facility, FACILITY_ID)
        if facility is None:
            print(f"Facility {FACILITY_ID} not found — run the app first to auto-create it.")
            sys.exit(1)
        capacity = facility.cooling_capacity_mw

        # Collect timestamps already in the DB to avoid duplicates
        existing_ops = {
            row[0] for row in db.execute(
                text("SELECT timestamp FROM operational_readings WHERE facility_id = :fid"),
                {"fid": FACILITY_ID},
            ).fetchall()
        }
        existing_sen = {
            row[0] for row in db.execute(
                text("SELECT timestamp FROM sensor_readings WHERE facility_id = :fid"),
                {"fid": FACILITY_ID},
            ).fetchall()
        }

        ops, sensors = _make_rows(FACILITY_ID, capacity)

        new_ops = [r for r in ops if r.timestamp not in existing_ops]
        new_sen = [r for r in sensors if r.timestamp not in existing_sen]

        db.add_all(new_ops)
        db.add_all(new_sen)
        db.commit()

        print(f"Inserted {len(new_ops)} operational rows and {len(new_sen)} sensor rows "
              f"for facility {FACILITY_ID} ({facility.name}).")
        print(f"Skipped {len(ops)-len(new_ops)} duplicate operational, "
              f"{len(sensors)-len(new_sen)} duplicate sensor rows.")


if __name__ == "__main__":
    main()
