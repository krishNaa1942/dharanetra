import math
import random
from datetime import datetime, timezone

from simulator.scenarios import SCENARIOS, Scenario

DIURNAL_AMPLITUDE = 5.0
HUMIDITY_BASE = 52.0
HUMIDITY_DIURNAL = 6.0
MAKEUP_TDS = 180.0


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class Generator:
    def __init__(self, scenario: Scenario = SCENARIOS["NORMAL"]):
        self.scenario = scenario
        self.tds = scenario.tds_target if scenario.tds_target is not None else MAKEUP_TDS * 4.7
        self.phase = random.uniform(0.0, math.tau)

    def step(self, now: datetime | None = None) -> dict:
        scenario = self.scenario
        now = now or datetime.now(timezone.utc)
        day_fraction = (now.hour + now.minute / 60.0) / 24.0

        ambient_temperature = _clamp(
            26.0
            + scenario.temperature_offset
            + math.sin((day_fraction - 0.375) * math.tau) * DIURNAL_AMPLITUDE
            + random.gauss(0.0, 0.4),
            10.0,
            48.0,
        )
        humidity = _clamp(
            HUMIDITY_BASE
            + scenario.humidity_offset
            + math.sin(day_fraction * math.tau) * HUMIDITY_DIURNAL
            + random.gauss(0.0, 2.0),
            15.0,
            100.0,
        )
        server_load = _clamp(
            scenario.server_load
            + math.sin(day_fraction * math.tau + self.phase) * 0.05
            + random.gauss(0.0, 0.015),
            0.1,
            1.0,
        )
        cooling_load = _clamp(
            55.0
            + 30.0 * server_load
            + (ambient_temperature - 26.0) * 1.2
            + random.gauss(0.0, 1.5),
            20.0,
            100.0,
        )
        water_demand = max(0.0, scenario.water_multiplier * cooling_load * 8.2 + random.gauss(0.0, 4.0))
        evaporation_share = _clamp(0.62 - humidity * 0.002, 0.30, 0.70)
        blowdown_share = 0.135 * scenario.water_multiplier
        equilibrium_tds = MAKEUP_TDS * (1.0 + evaporation_share / max(blowdown_share, 0.02))
        target_tds = scenario.tds_target if scenario.tds_target is not None else equilibrium_tds
        self.tds += (target_tds - self.tds) * 0.04 + random.gauss(0.0, 3.0)

        tds = max(100.0, self.tds)
        orp = _clamp(315.0 - (tds - 800.0) * 0.03 + random.gauss(0.0, 5.0), 150.0, 450.0)
        ph = _clamp(7.45 - max(0.0, tds - 900.0) * 0.0002 + random.gauss(0.0, 0.05), 6.0, 9.0)
        conductivity = max(0.01, tds * 0.002 + random.gauss(0.0, 0.01))
        blowdown_rate = max(
            0.0, water_demand * blowdown_share * scenario.blowdown_multiplier + random.gauss(0.0, 2.0)
        )
        flow_rate = max(0.0, water_demand + random.gauss(0.0, 5.0))
        stp_share = _clamp(scenario.stp_share + random.gauss(0.0, 0.02), 0.0, 1.0)
        water_temperature = ambient_temperature + 3.0

        return {
            "sensor": {
                "timestamp": now.isoformat(),
                "ph": round(ph, 2),
                "tds": round(tds, 1),
                "orp": round(orp, 1),
                "conductivity": round(conductivity, 3),
                "temperature": round(water_temperature, 2),
                "flow_rate": round(flow_rate, 1),
                "blowdown_rate": round(blowdown_rate, 1),
            },
            "operations": {
                "timestamp": now.isoformat(),
                "server_load": round(server_load * 100.0, 1),
                "cooling_load": round(cooling_load, 1),
                "water_demand": round(water_demand, 1),
                "freshwater_intake": round(water_demand * (1.0 - stp_share), 1),
                "stp_water_available": round(stp_share * 100.0, 1),
            },
            "scenario": {
                "key": scenario.key,
                "label": scenario.label,
                "severity": scenario.severity,
            },
            "context": {
                "ambient_temperature": round(ambient_temperature, 2),
                "humidity": round(humidity, 1),
                "evaporation_share": round(evaporation_share, 3),
            },
        }