export interface SensorReading {
  id: number;
  facility_id: number;
  timestamp: string;
  ph: number;
  tds: number;
  orp: number;
  conductivity: number;
  temperature: number;
  flow_rate: number;
  blowdown_rate: number;
}

export interface OperationalReading {
  id: number;
  facility_id: number;
  timestamp: string;
  server_load: number;
  cooling_load: number;
  water_demand: number;
  freshwater_intake: number;
  stp_water_available: number;
}

export interface QualityResponse {
  score: number;
  band: string;
  components: Record<string, number>;
  note: string;
  readings: Omit<SensorReading, "id" | "facility_id" | "timestamp">;
}

export interface DecisionResponse {
  water_quality_score: number;
  quality_band: string;
  decision: string;
  reason: string;
  confidence: number;
  context: {
    cooling_load: number;
    stp_share: number;
    tds: number;
    orp: number;
    ph: number;
    blowdown_rate: number;
  };
  event: { type: string; volume_l_min: number };
}

export interface ForecastInterval {
  low: number | null;
  high: number | null;
}

export interface ForecastHorizon {
  minutes: number;
  predicted_water_demand: number;
  low: number | null;
  high: number | null;
}

export interface ForecastResponse {
  predicted_cooling_load: number;
  predicted_water_demand: number;
  predicted_blowdown: number;
  forecast_horizon_minutes: number;
  model_version: string;
  weather_from_open_meteo: boolean;
  schema_version?: number;
  metrics: Record<string, { mae: number; rmse: number; r2: number }>;
  intervals: {
    water_demand_30: ForecastInterval;
    cooling_load_30: ForecastInterval;
  } | null;
  horizons: ForecastHorizon[] | null;
  feature_importance: Record<string, { feature: string; importance: number }[]>;
  baseline_persistence?: Record<string, Record<string, { mae: number | null }>>;
}

export interface ForecastAccuracyPoint {
  as_of: string;
  predicted_water_demand: number;
  actual_water_demand: number;
  error_water_demand: number;
  predicted_water_demand_low: number | null;
  predicted_water_demand_high: number | null;
  predicted_cooling_load: number;
  actual_cooling_load: number;
  error_cooling_load: number;
}

export interface ForecastAccuracyMetric {
  samples: number;
  mae: number | null;
  rmse: number | null;
  training_mae: number | null;
  drift_ratio: number | null;
  status: string;
}

export interface ForecastAccuracyResponse {
  verified: ForecastAccuracyPoint[];
  summary: {
    water_demand: ForecastAccuracyMetric;
    cooling_load: ForecastAccuracyMetric;
  };
}

export interface ModelOverviewResponse {
  current: {
    model_version: string;
    trained_at: string;
    metrics: Record<string, unknown>;
    source: string;
  } | null;
  history: {
    model_version: string;
    trained_at: string;
    train_rows: number;
    test_rows: number;
    demand_mae: number;
    demand_r2: number;
    cooling_mae: number;
    promoted: boolean;
    reason: string | null;
  }[];
}

export interface RetrainResponse {
  model_version: string;
  promoted: boolean;
  reason: string;
  train_rows: number;
  test_rows: number;
  metrics: {
    cooling_load: { mae: number; rmse: number; r2: number };
    water_demand: { mae: number; rmse: number; r2: number };
  };
  elapsed_seconds: number;
}

export interface ImpactResponse {
  window_hours: number;
  water_volume_l: number;
  reclaimed_volume_l: number;
  freshwater_volume_l: number;
  blowdown_volume_l: number;
  reuse_rate_pct: number;
  freshwater_reduction_pct: number;
  recovered_blowdown_l: number;
  recovery_assumption: number;
  wue_total_l_per_kwh: number | null;
  wue_freshwater_l_per_kwh: number | null;
  it_energy_kwh: number;
}

export interface WaterEvent {
  id: number;
  event_type: string;
  timestamp: string;
  volume: number | null;
  status: string;
}

export interface BaselineScenario {
  scenario: string;
  water_demand_l: number;
  baseline_freshwater_l: number;
  dharanetra_freshwater_l: number;
  reclaimed_l: number;
  freshwater_reduction_pct: number;
  avg_tds_ppm: number;
}

export interface BaselineResponse {
  rows: number;
  scenarios: BaselineScenario[];
  totals: BaselineScenario;
}

export interface HealthResponse {
  status: string;
  database: boolean;
  version: string;
  uptime_seconds: number;
  model_version: string | null;
  model_input_drift: {
    status: "OK" | "DRIFT" | "UNMONITORED";
    flagged: { feature: string; z_score: number; live_mean: number; train_mean: number }[];
    monitored: string[];
    note: string;
  };
  retention: { enabled: boolean; days: number; check_hours: number };
  auto_retrain: { enabled: boolean; check_hours: number };
  mqtt: Record<string, unknown>;
}

export interface Facility {
  id: number;
  name: string;
  location: string;
  cooling_capacity_mw: number;
  created_at: string;
}

export interface TwinState {
  as_of: string;
  status: "OK" | "DEGRADED" | "INSUFFICIENT_DATA";
  model: { name: string; parameters: Record<string, number | number[]> };
  cycles: number | null;
  flows: {
    reclaimed_lpm: number;
    makeup_lpm: number;
    evaporation_lpm: number;
    drift_lpm: number;
    blowdown_lpm: number;
  } | null;
  tds: {
    measured_latest: number | null;
    equilibrium: number | null;
    tau_minutes: number | null;
    trajectory: Record<string, number | null>;
    slope_ppm_per_min: number | null;
    status: "IN_BALANCE" | "RISING" | "FALLING" | "INSUFFICIENT";
  };
  tanks: {
    reclaimed_buffer_pct: number | null;
    blowdown_utilization_pct: number | null;
  };
  water_balance: {
    demand_lpm: number;
    reclaimed_supply_lpm: number;
    makeup_required_lpm: number;
    makeup_taken_lpm: number;
    uncovered_lpm: number;
    status: string;
  } | null;
  facility_scale: { recirculation_lpm: number; system_volume_l: number } | null;
  freshness: { sensor_seconds: number; ops_seconds: number } | null;
}

export const FACILITY_ID = 1;

export const SCENARIOS: { name: string; description: string }[] = [
  { name: "NORMAL", description: "Steady telemetry: moderate load, healthy recycled water" },
  { name: "HIGH_TEMPERATURE", description: "Hot ambient day — ramps cooling load, water demand, TDS" },
  { name: "HIGH_LOAD", description: "Peak server load — demand rises toward tower capacity" },
  { name: "HIGH_TDS", description: "Declining recycled-water quality stresses the water check" },
  { name: "LOW_STP_SUPPLY", description: "Reclaimed supply dips — freshwater makes up the gap" },
  { name: "WATER_STRESS", description: "Severe supply shortage + polluted reuse water" },
  { name: "UNSAFE_BLOWDOWN", description: "Blowdown crosses thresholds — reuse blocked, ZLD escalates" },
  { name: "RECOVERY", description: "Recovery mode after an anomaly clears" },
];