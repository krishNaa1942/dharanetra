# Dharanetra

AI-powered water intelligence platform for data centers: connects environmental data, operational data and water-quality telemetry to forecast cooling-water demand, optimize the use of treated wastewater, identify water-quality anomalies, recommend reuse/treatment pathways, and maintain a traceable digital water record.

## Architecture

```
                         DHARANETRA
                              │
       ┌──────────────────────┼──────────────────────┐
       │                      │                      │
 EXTERNAL DATA          SIMULATED IoT           USER INPUT
       │                      │                      │
 Open-Meteo             Python Sensor          Facility
 (Hyderabad)            Simulator               Config
       │                      │                      │
       └──────────────┬───────┴──────────────────────┘
                      ↓
               DATA INGESTION  (FastAPI)
                      ↓
                PostgreSQL / SQLite (dev)
                      ↓
             ┌─────────┴─────────┐
             ↓                   ↓
       AI FORECASTING       WATER QUALITY
       (next phase)          (next phase)
             └─────────┬─────────┘
                       ↓
                 DECISION ENGINE
                       ↓
                 REACT DASHBOARD
```

## Repo layout

```
backend/
  app/            FastAPI application (routers, models, schemas, services)
  simulator/      Physics-based simulated IoT feed (scenarios, generator, CLI)
  tests/          pytest suite
ml/               Dataset, training, evaluation (demand-forecast models, baseline comparison)
frontend/         React + TypeScript + Vite dashboard
infrastructure/   docker-compose (PostgreSQL, mosquitto MQTT broker)
docs/             architecture.md, api.md
```

## MVP status

| Capability                                                                  | Status |
| --------------------------------------------------------------------------- | ------ |
| Data models (facilities, sensors, operations, forecasts, decisions, events) | Built  |
| FastAPI backend: health, facilities, sensors, operations, weather, forecast | Built  |
| Physics-based sensor simulator (8 scenarios)                                | Built  |
| Weather integration (Open-Meteo, Hyderabad)                                 | Built  |
| MQTT transport (simulator -> broker -> subscriber -> DB)                    | Built  |
| AI demand forecasting (GBM/RF, 30-min horizon, MAE/RMSE/R2 + baseline)      | Built  |
| Historical dataset generation (52.8k scenario-labeled rows)                 | Built  |
| `/api/forecast/demand` serving endpoint                                     | Built  |
| Water-quality score (weighted + worst-parameter blend, 4 bands) | Built |
| Decision engine (REUSE / RO / BLOCK + ZLD) + event ledger       | Built |
| Impact engine (reuse rate, freshwater reduction, WUE, blowdown recovery) | Built |
| Baseline-vs-Dharanetra comparison (measured from dataset)       | Built |
| Simulator scenario control via REST (dashboard -> simulator)    | Built |
| Digital twin: mass-balance model + TDS trajectory + balance flags (`/api/twin`) | Built |
| React dashboard (command center, twin, forecast, quality, events, impact) | Built |

## Quick start

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

### Run the API (dev default: SQLite, zero-config)

```bash
uvicorn app.main:app --reload
```

Docs at `http://127.0.0.1:8000/docs`.

### Database migrations (Alembic)

Migrations run automatically on API startup. Manual usage from `backend/`:

```bash
.venv/bin/alembic current        # version
.venv/bin/alembic upgrade head   # apply
.venv/bin/alembic downgrade base # roll back (dev only)
```

The baseline migration creates all tables with composite `(facility_id, timestamp)`
indexes and seeds the `DC-HYD-01` facility. Databases created before the
migration switch are demo data — back them up first, then delete:

```bash
bash infrastructure/backup_db.sh   # SQLite copy or Postgres pg_dump
rm backend/dharanetra.db           # recreated (migrated) on next start
```

### Data retention

Readings/forecasts older than `RETENTION_DAYS` (default 90, `0` disables) are
purged by a background task every `RETENTION_CHECK_HOURS` hours.

### Auto-retrain (drift loop)

With `AUTO_RETRAIN_ENABLED=true`, a background task re-checks forecast accuracy
every `AUTO_RETRAIN_CHECK_HOURS` (default 6) and triggers the gated retrain
pipeline when any target is flagged `DRIFT`. Promotion is always conditional:
the new model only replaces the serving one when its test MAE is ≥ 3% better,
so a drift-triggered run can never downgrade the system.

### Observability

- `GET /api/health` — DB probe, uptime, serving model, retention/auto-retrain
  config, live MQTT state.
- `GET /api/health/metrics` — Prometheus-format counters (HTTP by route/status,
  retrains) and gauges (uptime, drift status).
- Request logging middleware — every request is logged with duration.

### MQTT-TLS

Real-sensor path: set `MQTT_TLS=true`, `MQTT_CA_CERT` to the broker CA (PEM),
optionally `MQTT_CLIENT_CERT`/`MQTT_CLIENT_KEY` for mutual TLS, and
`MQTT_USERNAME`/`MQTT_PASSWORD` for auth. The watchdog pauses with a clear
log message if TLS is enabled without a CA (no crash loops).

### Run the simulated sensor feed

```bash
python -m simulator.sensor_simulator --scenario HIGH_LOAD --interval 5 --api-url http://127.0.0.1:8000
```

Runs forever until Ctrl+C; `--steps N` for a fixed number of readings. Without `--api-url` it prints JSON only.
The simulator retries short REST outages (API restarts) instead of dying: sensors/operations
posts and the scenario poll each back off 1.5-4.5 s across three attempts.

**Multi-facility**: each simulator instance becomes one site. Start a second one
for a new facility (name + location are registered automatically):

```bash
python -m simulator.sensor_simulator --api-url http://127.0.0.1:8000 \
  --facility DC-PUN-02 --facility-location Pune --scenario HIGH_TEMPERATURE
```

The dashboard header has a facility selector (all panels re-scope to the chosen
site) plus a `+` form to register facilities manually.

### Postgres instead of SQLite

```bash
docker compose -f infrastructure/docker-compose.yml up -d
cp .env.example .env   # DATABASE_URL already points at the compose Postgres
```

### MQTT transport (simulator -> broker -> backend)

The backend subscribes to `dharanetra/+/sensors` and `dharanetra/+/operations` when
MQTT is enabled (default). Start a broker (docker compose includes mosquitto; any
MQTT 3.1.1 broker works, e.g. `pip install amqtt && amqtt -c broker_config.yml`),
then publish:

```bash
python -m simulator.sensor_simulator --transport mqtt --scenario WATER_STRESS --interval 5
```

### ML: dataset generation + training

```bash
cd ml
pip install -r requirements.txt
python generate_dataset.py                  # ~53k scenario-labeled rows -> ml/data/
python training/train_demand_model.py       # trains RF + GBM, saves best + metadata
```

Serving is already wired: `GET /api/forecast/demand?facility_id=1` loads the saved
model, pulls the latest operational reading + live Hyderabad weather, and returns
the 30-min ahead cooling load, water demand, and blowdown forecast.

### Intelligence: quality, decisions, impact, events

```bash
# Water-quality score (SAFE / TREATMENT / HIGH_RISK / UNSAFE) for the facility
curl "http://127.0.0.1:8000/api/water-quality/current?facility_id=1"

# Decision with confidence + reason (REUSE / RO / BLOCK + ZLD), writes an event
curl "http://127.0.0.1:8000/api/water-quality/decision/current?facility_id=1"

# 24h impact window: reuse rate, freshwater reduction %, WUE, blowdown recovery
curl "http://127.0.0.1:8000/api/metrics/impact?facility_id=1&hours=24"

# Baseline-vs-Dharanetra comparison measured from the 52.8k-row dataset
curl "http://127.0.0.1:8000/api/metrics/baseline"

# Event ledger (WATER_REUSED / RO_TREATMENT / ZLD / DISCHARGE / ...)
curl "http://127.0.0.1:8000/api/events?facility_id=1"

# Scenario control — the simulator polls this and hot-swaps live
curl -X POST "http://127.0.0.1:8000/api/simulator/control" \
  -H "Content-Type: application/json" -d '{"facility_id":1,"scenario":"WATER_STRESS"}'

python -m simulator.sensor_simulator --transport rest \
  --api-url http://127.0.0.1:8000 --control-url http://127.0.0.1:8000
```

### Dashboard

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 -> http://127.0.0.1:8000 (CORS enabled)
npm run build      # tsc + vite production bundle (split: app ~28 kB, charts lazy chunk)
npm run lint       # eslint (typescript-eslint + react-hooks)
```

Tabs: Command Center (live KPIs + scenario switch), Digital Twin (STP -> tower ->
reuse loop diagram), AI Forecast, Water Quality (score + decision), Events, Impact.

### Tests and lint

```bash
cd backend
pytest
ruff check .
```

## Scenarios (simulator)

`NORMAL`, `HIGH_TEMPERATURE`, `HIGH_LOAD`, `HIGH_TDS`, `LOW_STP_SUPPLY`, `WATER_STRESS`, `UNSAFE_BLOWDOWN`, `RECOVERY`

The generator models real relationships: temperature/IT load -> cooling load -> water demand -> TDS concentration -> blowdown, so the data is meaningful rather than random.

See `docs/architecture.md` and `docs/api.md` for details.
