# Dharanetra API

All routes are served by FastAPI behind the `/api` prefix. Interactive docs at `http://127.0.0.1:8000/docs`.

## Facilities

| Method | Path | Description |
|---|---|---|
| GET | `/api/facilities` | List facilities |
| POST | `/api/facilities` | Create facility (idempotent by `name`: returns existing) |

```json
POST /api/facilities
{
  "name": "DC-HYD-01",
  "location": "Hyderabad",
  "cooling_capacity_mw": 100.0
}
```

## Sensors (simulated IoT water quality)

| Method | Path | Description |
|---|---|---|
| POST | `/api/sensors` | Record one sensor reading |
| GET | `/api/sensors/latest?facility_id=1` | Latest reading for facility |
| GET | `/api/sensors/history?facility_id=1&limit=200&offset=0` | Reading history, newest first (limit up to 20 000) |

```json
POST /api/sensors
{
  "facility_id": 1,
  "timestamp": "2026-08-17T10:30:00+00:00",
  "ph": 7.32,
  "tds": 840.0,
  "orp": 278.0,
  "conductivity": 1.68,
  "temperature": 29.4,
  "flow_rate": 421.0,
  "blowdown_rate": 63.0
}
```

`timestamp` is optional; the API timestamps with UTC `now` when omitted.

## Operations (load / demand / supply)

| Method | Path | Description |
|---|---|---|
| POST | `/api/operations` | Record one operational reading |
| GET | `/api/operations/latest?facility_id=1` | Latest reading |
| GET | `/api/operations/history?facility_id=1&limit=200` | History, newest first (limit up to 20 000) |

```json
POST /api/operations
{
  "facility_id": 1,
  "timestamp": "2026-08-17T10:30:00+00:00",
  "server_load": 72.0,
  "cooling_load": 76.0,
  "water_demand": 628.0,
  "freshwater_intake": 188.0,
  "stp_water_available": 70.0
}
```

Units: loads and availability as percent; water flows in L/min.

## Weather (real external data)

| Method | Path | Description |
|---|---|---|
| GET | `/api/weather/current` | Current weather for Hyderabad from Open-Meteo |

```json
GET /api/weather/current
{
  "source": "open-meteo",
  "location": "17.385, 78.4867",
  "retrieved_at": "2026-08-17T10:30:00+00:00",
  "current": {
    "temperature_2m": 29.4,
    "relative_humidity_2m": 58,
    "precipitation": 0.0,
    "wind_speed_10m": 12.6
  }
}
```

`current` is `null` if Open-Meteo is unreachable (the endpoint never fails hard).

## Forecast

| Method | Path | Description |
|---|---|---|
| GET | `/api/forecast/demand?facility_id=1` | 30-min ahead cooling/water/blowdown forecast from trained model + latest ops + live weather |
| GET | `/api/forecast/accuracy?facility_id=1&hours=48&limit=200` | Actual-vs-predicted pairs (predictions scored against the reading at `timestamp + 30 min`, ±5 min tolerance), live MAE/RMSE per target, drift status |

```json
GET /api/forecast/accuracy?facility_id=1
{
  "verified": [
    {
      "as_of": "2026-08-17T06:58:00+00:00",
      "predicted_water_demand": 500.0,
      "actual_water_demand": 515.0,
      "error_water_demand": 15.0,
      "predicted_cooling_load": 80.0,
      "actual_cooling_load": 81.0,
      "error_cooling_load": 1.0
    }
  ],
  "summary": {
    "water_demand": {
      "samples": 120,
      "mae": 12.05,
      "rmse": 17.3,
      "training_mae": 13.69,
      "drift_ratio": 0.88,
      "status": "OK"
    }
  }
}
```

Drift status: `OK` (live MAE ≤ 1.5× training), `DRIFT` (worse than 1.5× training —
retrain the model), `INSUFFICIENT_DATA` (< 6 verified pairs yet), `UNMONITORED`
(no model artifacts to compare against). Read-only, safe to poll.

## Model lifecycle

| Method | Path | Description |
|---|---|---|
| GET | `/api/models` | Serving model (version, metrics, source) + every training run (promoted or kept, with reason) |
| POST | `/api/models/retrain` | Train on live operational readings (requires 500+ rows with ambient weather) and promote only if demand MAE improves ≥ 3% vs serving; `409` otherwise |

Retraining data: the sensor simulator records `ambient_temperature`/`humidity`
on every operational reading (migration `0002`); the pipeline builds cyclic
time features, lags targets per facility, holds out the newest 20%, and runs
the same gradient boosting the original model used. Promotion rewrites
`ml/models/` artifacts (version `gradient_boosting-v2`, `-v3`, …) and resets
the inference cache — the next `/forecast/demand` call serves the new model.
Every run lands in `model_versions` with MAE/RMSE/R² and the promotion reason,
so a `DRIFT` status is actionable from the dashboard.

```json
GET /api/forecast/demand?facility_id=1
{
  "facility_id": 1,
  "as_of": "2026-08-17T05:47:34+00:00",
  "forecast_horizon_minutes": 30,
  "predicted_cooling_load": 81.6,
  "predicted_water_demand": 736.8,
  "predicted_blowdown": 99.5,
  "model_version": "gradient_boosting-v1",
  "weather_from_open_meteo": true,
  "metrics": { "water_demand": { "mae": 13.69, "rmse": 20.59, "r2": 0.9245 }, ... },
  "features": { "hour_sin": 0.998, "...": "..." }
}
```

`409` when the facility has no operational readings yet (seed with the simulator);
`503` when no trained model exists at `ml/models/` (run `ml/training/train_demand_model.py`).

## Operations & observability

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | Status, DB probe, version, uptime, serving model, retention + auto-retrain config, live MQTT state |
| GET | `/api/health/metrics` | Prometheus text exposition: HTTP request counters by method/route/status, uptime gauge, model-drift gauge, retrain counter |

Every HTTP request is logged (method, route, status, duration) and counted.
MQTT keeps a live status (connected, broker, TLS, messages seen) surfaced in
health — the watchdog retries with exponential backoff (5s → 60s) and pauses
with a clear error if TLS is enabled without a CA.

## Water quality

| Method | Path | Description |
|---|---|---|
| GET | `/api/water-quality/current?facility_id=1` | Composite score 0-100, band, component scores, last reading |
| GET | `/api/water-quality/decision/current?facility_id=1` | Read-only evaluation (REUSE/RO/BLOCK) with confidence + reason — writes nothing |
| POST | `/api/water-quality/decision/evaluate` | Persist a decision row + ledger event `{"facility_id": 1}` |

Score = `100 * (0.6 * weighted + 0.4 * worst_component)`, components weighted
tds 0.35 / orp 0.25 / ph 0.2 / conductivity 0.10 / temperature 0.10.
Bands: `SAFE >= 85`, `TREATMENT >= 65`, `HIGH_RISK >= 40`, `UNSAFE < 40`.
(Prototype thresholds — not regulatory standards.)

```json
GET /api/water-quality/current?facility_id=1
{
  "facility_id": 1,
  "reading_id": 42,
  "score": 100.0,
  "band": "SAFE",
  "components": { "tds": 1.0, "orp": 1.0, "ph": 1.0, "conductivity": 1.0, "temperature": 1.0 },
  "readings": { "ph": 7.3, "tds": 894.3, "orp": 281.2, "conductivity": 1.79, "temperature": 30.1 }
}
```

`409` when the facility has no sensor readings yet.

## Decision engine

`GET /api/water-quality/decision/current?facility_id=1` evaluates the latest
telemetry read-only (no DB writes — safe to poll from the dashboard).
`POST /api/water-quality/decision/evaluate` with body `{"facility_id": 1}` runs
the same evaluation AND persists a `decisions` row plus a `water_events` entry
(the audit trail is explicit, not a side effect of reads). The body accepts an
optional `request_id` idempotency key: resubmitting the same `request_id`
replays the persisted decision without writing anything new (verified live:
identical timestamps, a single ledger event).

- `SAFE` -> `REUSE` to the cooling tower
- `TREATMENT` / `HIGH_RISK` -> `RO` (reverse osmosis pre-treatment)
- `UNSAFE` -> `BLOCK` (no reuse; blowdown sent to wastewater) with ZLD escalation

Response includes decision + confidence + threshold-based reason (with the STP
supply context, e.g. blending freshwater when STP is constrained).
`409` when the facility has no sensor readings yet.

## Impact metrics

| Method | Path | Description |
|---|---|---|
| GET | `/api/metrics/impact?facility_id=1&hours=24` | 24h window: reuse rate, freshwater reduction %, volumes, WUE |
| GET | `/api/metrics/baseline` | Baseline-vs-Dharanetra comparison measured from the 52.8k-row dataset |

```json
GET /api/metrics/impact?facility_id=1&hours=24
{
  "facility_id": 1,
  "window_hours": 24,
  "reuse_rate_pct": 70.0,
  "freshwater_reduction_pct": 70.0,
  "water_consumed_l": 312000,
  "freshwater_volume_l": 93600,
  "reclaimed_volume_l": 218400,
  "blowdown_volume_l": 336000,
  "recovered_blowdown_l": 218400,
  "recovery_assumption": 0.65,
  "wue_total_l_per_kwh": 0.52,
  "wue_freshwater_l_per_kwh": 0.156
}
```

`409` when no operational readings exist in the window. WUE uses the facility's
cooling capacity weighted by server load; the 24h window over a running demo
understates long-run WUE (prototype, not a benchmark).

## Digital twin (mass-balance model)

| Method | Path | Description |
|---|---|---|
| GET | `/api/twin?facility_id=1` | Mass-balance model of the cooling loop: derived flows, cycles of concentration, TDS equilibrium + trajectory, tank levels, freshwater balance |

```json
GET /api/twin?facility_id=1
{
  "as_of": "2026-08-17T08:19:06+00:00",
  "status": "OK",
  "model": { "name": "mass_balance_v1", "parameters": { "makeup_tds_ppm": 250, "evaporation_fraction": 0.0056, "...": "..." } },
  "cycles": 1.15,
  "flows": { "reclaimed_lpm": 436.6, "makeup_lpm": 179.2, "evaporation_lpm": 12.6, "drift_lpm": 1.12, "blowdown_lpm": 83.5 },
  "tds": {
    "measured_latest": 873.0, "equilibrium": 287.0, "tau_minutes": 295.0,
    "trajectory": { "30": 816.6, "60": 765.5, "120": 677.6 },
    "slope_ppm_per_min": null, "status": "RISING"
  },
  "tanks": { "reclaimed_buffer_pct": 71.0, "blowdown_utilization_pct": 41.0 },
  "water_balance": { "demand_lpm": 615.8, "reclaimed_supply_lpm": 436.6,
    "makeup_required_lpm": 179.2, "makeup_taken_lpm": 179.2, "uncovered_lpm": 0.0, "status": "ADEQUATE" },
  "facility_scale": { "recirculation_lpm": 2550.0, "system_volume_l": 25000.0 },
  "freshness": { "sensor_seconds": 12, "ops_seconds": 12 }
}
```

What the model does (a real loop-balance, not a dashboard decoration):

- **Derived flows** — recirculation from facility MW × loading; evaporation and
  drift as fixed fractions of recirculation (assumptions are returned in
  `model.parameters`); blowdown is metered.
- **Cycles of concentration** N = (E+B+D)/(B+D), capped at `max_cycles`; the
  circulating-water TDS relaxes to the equilibrium N × makeup-TDS with
  time constant τ = system volume / (B+D). `tds.trajectory` shows where TDS
  lands in 30/60/120 min; `tds.status` is `RISING` (scaling risk), `FALLING`
  (under-cycled, can reuse more) or `IN_BALANCE`.
- **Balance checks** — `tanks.reclaimed_buffer_pct` follows the STP share of
  demand; `blowdown_utilization_pct` compares blowdown to ZLD processing
  capacity; `water_balance.status` flags `SHORTFALL` (makeup cannot cover the
  gap to demand) vs `SURPLUS`/`ADEQUATE`.
- **Freshness** — `status` downgrades to `DEGRADED` when either feed is older
  than the freshness margin, `INSUFFICIENT_DATA` with no readings at all.

## Events

| Method | Path | Description |
|---|---|---|
| GET | `/api/events?facility_id=1&limit=50` | Event ledger, newest first |
| POST | `/api/events` | Record a custom event (event_type, description, severity) |

Built-in event types: `WATER_REUSED`, `RO_TREATMENT`, `ZLD`, `DISCHARGE`,
`TEST`, `SCENARIO_SWITCHED` (written by the API, not user-supplied).

## Simulator control

| Method | Path | Description |
|---|---|---|
| GET | `/api/simulator/control?facility_id=1` | Currently active scenario |
| POST | `/api/simulator/control` | Switch scenario `{"facility_id": 1, "scenario": "WATER_STRESS"}` |

```json
POST /api/simulator/control
{
  "facility_id": 1,
  "scenario": "WATER_STRESS",
  "updated_at": "2026-08-17T06:08:55.753365"
}
```

`422` for unknown scenarios. Add `--control-url http://127.0.0.1:8000` to the
simulator and it polls this endpoint, hot-swapping the active scenario live
(verified end-to-end: POST WATER_STRESS -> simulator switched its telemetry).

## MQTT ingress (replaces REST ingestion)

Publish JSON payloads (same fields as the REST bodies, facility comes from the topic):

```
dharanetra/<facility-name>/sensors      -> sensor_readings
dharanetra/<facility-name>/operations   -> operational_readings
dharanetra/<facility-name>/alerts       (reserved)
```

## Health

| Method | Path | Description |
|---|---|---|
| GET | `/api/health` | API + database status |

All endpoints support `facility_id` (defaults to `1`, `DC-HYD-01`). Simulator
CLI: `python -m simulator.sensor_simulator --transport rest|mqtt --api-url <url> --control-url <url> --scenario <name> --interval 5 [--steps N]`.