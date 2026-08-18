# Twin calibration (Phase 1)

The mass-balance twin starts from default physical assumptions
(`backend/app/services/twin_model.py`). Before trusting its numbers at a
pilot facility, calibrate it to the plant — the twin reports `DEGRADED`
until the model explains the measured data.

## Workflow

1. Import at least a few days of metered data (`POST /api/ingest/pilot`,
   see `docs/pilot/ingestion.md`).
2. Read the current state and the fit report:

   ```
   GET /api/twin/calibration?facility_id=1
   ```

   Response includes:

   | Field | Meaning |
   | --- | --- |
   | `source` | `defaults` (never calibrated) or `calibrated` |
   | `parameters.*` | the physical assumptions in use |
   | `closure.status` | `OK` (≤10% error) / `DEGRADED` (>10%) / `INSUFFICIENT_DATA` |
   | `closure.error_pct` | mean model-vs-measured TDS error over the last 7 days |
   | `fit.tau_minutes` | TDS relaxation time constant fitted from the data |
   | `fit.system_volume_l` | implied loop volume = fitted tau × (blowdown + drift) |
   | `fit.r_squared` | quality of the fit (needs a real TDS disturbance) |

3. Review the fit. If `r_squared` is poor (no real disturbance in the
   window), don't apply the fitted tau — wait for an operational event
   (blowdown change, load change).
4. Apply the calibrated values (partial update allowed):

   ```
   PUT /api/twin/calibration?facility_id=1
   Content-Type: application/json

   { "recirculation_lpm_per_mw": 1800, "system_volume_l_per_mw": 4000,
     "tau_minutes": 95 }
   ```

   Setting `tau_minutes` overrides the physical `volume / (blowdown+drift)`
   time constant used for the TDS trajectory and closure replay.

## Closure monitor

`GET /api/twin?facility_id=1` replays the twin model through the measured
history (7-day window) step by step — predicted TDS vs measured TDS. The
overall twin `status` is:

- `DEGRADED` when telemetry is stale **or** closure error > 10% (the model
  no longer explains the plant — recalibrate)
- `OK` when the model matches within 10%
- `INSUFFICIENT_DATA` when there is not enough history

The 10% threshold and 7-day window are constants in
`backend/app/services/twin_calibration.py`.

## Notes

- Per-facility values live in the `twin_calibrations` table; facilities
  without a row use the shared defaults.
- A facility that has never been calibrated reports `source: defaults` — a
  tell that its numbers are assumptions, not measurements.
- Fitted values are *suggestions*: the operator decides what to apply.