# Dharanetra Architecture

## What is being built

A digital prototype of an AI-powered water intelligence platform for data centers. The prototype:

1. observes conditions (real weather + simulated IoT + simulated operations),
2. will predict cooling/water demand (ML, built),
3. will assess water quality and recommend a pathway (REUSE / RO / ZLD / BLOCK, built),
4. will quantify impact (water reused, freshwater avoided, WUE, built),
5. maintains a traceable record of every event (event ledger, built).

## MVP boundary

| Layer | Source | Status |
|---|---|---|
| Weather | Open-Meteo (real, Hyderabad lat/lon) | Built |
| IoT water quality | Python sensor simulator | Built |
| Operations (load, demand, STP supply) | Python sensor simulator | Built |
| Transport | MQTT (broker -> subscriber) and REST, interchangeable | Built |
| Ingestion | FastAPI | Built |
| Persistence | SQLAlchemy + PostgreSQL (SQLite in dev) | Built |
| Demand forecasting | Gradient Boosting / Random Forest, 30-min horizon | Built |
| Historical dataset | 52.8k scenario-labeled rows (`ml/data/demand_dataset.csv`) | Built |
| Serving | `/api/forecast/demand` (model + live weather + latest ops) | Built |
| Water-quality score + decision engine | Rule-based prototype thresholds | Built |
| Impact engine (reuse rate, WUE, blowdown recovery) + event ledger | `/api/metrics/impact`, `/api/metrics/baseline`, `/api/events` | Built |
| Simulator scenario control | `/api/simulator/control`, polled by the simulator | Built |
| React dashboard + digital twin | Vite + React + TS + recharts | Built |
| Real sensors (ESP32/gateway) | — | Later phase |

## Data flow

```
Open-Meteo API               Sensor simulator
     │                            │
     │ temperature, humidity      │ ph, tds, orp, conductivity,
     │ forecast                   │ temperature, flow, blowdown
     ▼                            ▼
          FastAPI ingestion
                    │
                    ▼
              PostgreSQL
              ├─ facilities
              ├─ sensor_readings
              ├─ operational_readings
              ├─ forecasts
              ├─ decisions
              └─ water_events
```

## Simulator physics

The generator does not produce random numbers. Relationships modeled per step:

```
ambient temperature + server load          (scenario-adjusted, diurnal cycle)
              ↓
cooling_load = 55 + 30·server_load + 1.2·(temp − 26) + noise   [%]
              ↓
water_demand = cooling_load · 8.2                                [L/min]
              ↓
evaporation_share = 0.62 − 0.002·humidity        (drier air evaporates more)
blowdown_share  = 0.135
              ↓
TDS equilibrium = 180 · (1 + evaporation/blowdown)  (makeup TDS 180 ppm)
              ↓
blowdown, ORP, pH, conductivity derived from current TDS
              ↓
freshwater_intake = water_demand · (1 − stp_share)   [L/min]
```

Scenario overrides (temperature offset, server load, TDS target, STP supply share,
water/blowdown multipliers) shift these relationships to produce coherent NORMAL,
HIGH_LOAD, HIGH_TEMPERATURE, HIGH_TDS, LOW_STP_SUPPLY, WATER_STRESS, UNSAFE_BLOWDOWN
and RECOVERY conditions.

## Invariants kept intentionally out of scope (for now)

- No claim that sensor data alone proves water is safe; the quality score and
  decision thresholds are clearly labeled prototype thresholds, not regulatory standards.
- No direct control of RO/ZLD equipment; the system recommends/simulates pathways.
- Reported savings metrics must be measured from the actual simulation, not asserted.

## MQTT transport

Topics (broker default `localhost:1883`, enabled via `MQTT_ENABLED`):

```
dharanetra/<facility-name>/sensors
dharanetra/<facility-name>/operations
```

The backend subscribes with a watchdog task (`app/services/mqtt_subscriber.py`)
that reconnects every 5s when the broker is unavailable. Payloads are validated
with the same Pydantic schemas as the REST path, so brokers, transports and the
two ingress paths are interchangeable with real ESP32 sensors later. The REST
endpoints remain for testing and fallback.

## Demand forecast

Training (`ml/training/train_demand_model.py`) uses 52.8k scenario-labeled rows
generated at 30-minute cadence by the simulator physics (`ml/generate_dataset.py`).
Features: `hour_sin/hour_cos, day_of_week, server_load, ambient_temperature,
humidity, cooling_load, water_demand`. Targets: next-step (`t+30min`) cooling load
and water demand. Time-ordered 80/20 split; persistence (predict previous value,
when `train/` is run: actually the baseline) is the reference — Gradient Boosting
wins: water demand MAE 13.7 L/min (R² 0.92), cooling MAE 1.4% (R² 0.91).

Serving (`app/services/forecast.py`): loads the saved artifacts from `ml/models/`,
builds the feature vector from the latest operational reading + live Open-Meteo
weather, persists the forecast to `forecasts`, and returns metrics + features.

Reported model numbers always come from this measured evaluation (`ml/evaluation/metrics.json`),
not asserted.

## Quality, decision, impact, events

- **Quality score** (`app/services/water_quality.py`): `100 · (0.6·weighted + 0.4·worst)` where
  weighted uses tds 0.35 / orp 0.25 / ph 0.20 / conductivity 0.10 / temperature 0.10.
  Bands: SAFE ≥ 85, TREATMENT ≥ 65, HIGH_RISK ≥ 40, UNSAFE < 40. Prototype thresholds.
- **Decision engine** (`app/services/decision.py`): SAFE → REUSE, TREATMENT/HIGH_RISK → RO,
  UNSAFE → BLOCK (+ZLD escalation). Writes a `decisions` row and a `water_events` entry;
  reason includes STP-supply context (blend freshwater when STP is constrained).
- **Impact engine** (`app/services/impact.py`): 24h window over operational readings —
  reuse rate, freshwater reduction %, reclaimed/blowdown volumes, WUE in L/kWh using
  facility cooling capacity weighted by server load. Blowdown recovery assumed 65% (prototype).
- **Baseline comparison** (`ml/evaluation/baseline_comparison.py` → `ml/evaluation/baseline_comparison.json`,
  served at `/api/metrics/baseline`): measured across 52.8k rows — NORMAL-family scenarios ~70%
  freshwater reduction, WATER_STRESS 25%, LOW_STP_SUPPLY 30%, RECOVERY 85%; overall 64.7%.
- **Event ledger** (`/api/events`): WATER_REUSED, RO_TREATMENT, ZLD, DISCHARGE, SCENARIO_SWITCHED, TEST.
- **Scenario control** (`/api/simulator/control`): the simulator polls it (with `--control-url`)
  and hot-swaps the active scenario; verified end-to-end.
- **Digital twin** (`app/services/twin.py` → `/api/twin`): mass-balance model of the loop —
  derives un-metered flows (evaporation, drift, recirculation) from facility MW × loading,
  computes cycles of concentration and equilibrium TDS (tau = volume / losses), predicts the
  TDS trajectory 30-120 min ahead, tracks virtual tank levels and flags freshwater shortfalls.
  All assumptions are explicit in `model.parameters`. The dashboard twin tab renders the loop
  with animated flows, tank level bars and TDS trajectory/status chips.

## Dashboard

React + TypeScript + Vite (`frontend/`), dark command-center theme, six tabs. Polls the API
(5-60s intervals per endpoint); scenario control POSTs back to `/api/simulator/control`.
Tabs: Command Center, Digital Twin (SVG STP → cooling tower → check → decision → ledger,
animated flows + mass-balance readouts + TDS trajectory), AI Forecast (actual vs predicted),
Water Quality (score, components, decision), Events, Impact
(KPIs + baseline-vs-Dharanetra table). Production bundle: `npm run build` in `frontend/`.

## Next phases

1. Real sensors / gateway (ESP32) and MQTT-SSL.
2. Multi-facility + tenant support; Postgres in production.
3. Refined thresholds with a water expert; legally defensible standards.
4. More models (XGBoost, LSTM) and drift detection on the serving model.
5. Read-only ZLD/RO control recommendations wired to equipment APIs.