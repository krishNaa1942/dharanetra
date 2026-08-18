import random
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[0]
BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from simulator.generator import Generator
from simulator.scenarios import SCENARIOS

START = datetime(2025, 1, 1, tzinfo=timezone.utc)
CADENCE_MINUTES = 30
DAYS = 1100
STEPS_PER_DAY = 24 * 60 // CADENCE_MINUTES
OUTPUT = ML_DIR / "data" / "demand_dataset.csv"

SEED = 7


def schedule(day: int, step_in_day: int) -> str:
    if day % 31 == 0:
        return "WATER_STRESS"
    if day % 13 == 12:
        return "RECOVERY"
    if day % 17 == 0:
        return "HIGH_TDS"
    if day % 7 == 0:
        return "LOW_STP_SUPPLY"
    if day % 13 == 0 and step_in_day >= STEPS_PER_DAY // 2:
        return "UNSAFE_BLOWDOWN"
    hour = (step_in_day * CADENCE_MINUTES) // 60
    if 10 <= hour <= 16 and day % 2 == 0:
        return "HIGH_TEMPERATURE"
    if 9 <= hour <= 14 and day % 5 == 0:
        return "HIGH_LOAD"
    return "NORMAL"


def main() -> None:
    random.seed(SEED)
    generator = Generator(SCENARIOS["NORMAL"])
    total = DAYS * STEPS_PER_DAY
    started = time.perf_counter()

    header = (
        "timestamp,scenario,hour,day_of_week,ambient_temperature,humidity,"
        "server_load,cooling_load,water_demand,freshwater_intake,stp_water_available,"
        "ph,tds,orp,conductivity,flow_rate,blowdown_rate"
    )
    rows = [header]
    now = START
    step_index = 0
    for day in range(DAYS):
        for step_in_day in range(STEPS_PER_DAY):
            key = schedule(day, step_in_day)
            generator.scenario = SCENARIOS[key]
            step = generator.step(now)
            sensor = step["sensor"]
            operations = step["operations"]
            context = step["context"]
            hour_fraction = (step_in_day * CADENCE_MINUTES % 1440) / 60.0
            rows.append(
                (
                    f"{now.isoformat()},{key},{hour_fraction:.4f},"
                    f"{now.weekday()},{context['ambient_temperature']},"
                    f"{context['humidity']},{operations['server_load']},"
                    f"{operations['cooling_load']},{operations['water_demand']},"
                    f"{operations['freshwater_intake']},{operations['stp_water_available']},"
                    f"{sensor['ph']},{sensor['tds']},{sensor['orp']},"
                    f"{sensor['conductivity']},{sensor['flow_rate']},{sensor['blowdown_rate']}"
                )
            )
            now += timedelta(minutes=CADENCE_MINUTES)
            step_index += 1
            if step_index % 10000 == 0:
                print(f"{step_index}/{total} rows...")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text("\n".join(rows) + "\n")
    elapsed = time.perf_counter() - started
    print(f"Wrote {len(rows) - 1} rows to {OUTPUT} in {elapsed:.1f}s")


if __name__ == "__main__":
    main()