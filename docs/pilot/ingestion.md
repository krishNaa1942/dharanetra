# Pilot telemetry ingestion (Phase 0)

The pilot facility sends metered data as CSV files. The import endpoint is
idempotent: replaying a file (or overlapping batches) skips rows that are
already stored, so operators can safely re-upload or schedule recurring
imports.

## Endpoint

```
POST /api/ingest/pilot
```

Multipart form data:

| Field        | Required | Values                                    | Default   |
| ------------ | -------- | ----------------------------------------- | --------- |
| `facility_id`| yes      | existing facility id                      | —         |
| `source`     | no       | `metered` (instruments) / `simulated`     | `metered` |
| `file`       | yes      | CSV, UTF-8, first row = header            | —         |

Response:

```json
{
  "facility_id": 1,
  "source": "metered",
  "table": "sensor_readings",
  "rows_total": 288,
  "rows_inserted": 284,
  "rows_skipped": 4,
  "errors": [{ "row": 17, "message": "..." }]
}
```

`errors` lists every rejected row with its 1-based CSV line number; valid rows
are still imported. One file must contain **either** water-quality sensor
columns **or** operations columns — not both (HTTP 422).

## Sensor (water-quality) template

```
timestamp,ph,tds,orp,conductivity,temperature,flow_rate,blowdown_rate,calcium_hardness_mgl,alkalinity_mgl
2026-08-10T00:00:00,7.32,840.0,278.0,1.68,29.4,421.0,63.0,280.0,145.0
```

`ph`, `tds`, `orp`, `conductivity`, `temperature`, `flow_rate` and
`blowdown_rate` are required. Units: ph — pH units; tds — mg/L; orp — mV;
conductivity — mS/cm; temperature — °C; flow_rate and blowdown_rate — L/min.
`calcium_hardness_mgl` and `alkalinity_mgl` (as CaCO3) are optional; when
present the twin computes the LSI/RSI stability indices and scores the
scaling/corrosion balance.

## Operations template

```
timestamp,server_load,cooling_load,water_demand,freshwater_intake,stp_water_available,ambient_temperature,humidity
2026-08-10T00:00:00,72.0,76.0,628.0,188.0,70.0,31.2,55.0
```

`server_load`, `cooling_load`, `water_demand`, `freshwater_intake` and
`stp_water_available` are required (units: MW for loads, L/min for flows);
`ambient_temperature` (°C) and `humidity` (%) are optional (empty cell =
unknown).

## Rules

- `timestamp` is ISO-8601. Naive timestamps are interpreted as UTC;
  timezone-aware timestamps are converted to UTC. Rows within the same file
  should be at the facility's instrument cadence (e.g. 5 minutes).
- A row is skipped (not an error) when a `(facility_id, timestamp, source)`
  row already exists — this is what makes imports idempotent.
- All stored rows carry a `source` column (`metered` for pilot imports,
  `simulated` for the simulator/REST default) so twin and reporting logic can
  treat instrument data and synthetic data differently.
- Row-level value errors (non-numeric, out-of-range, malformed timestamp) are
  reported per row; the import continues.