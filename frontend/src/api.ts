import { FACILITY_ID } from "./types";
import type {
  BaselineResponse,
  DecisionResponse,
  Facility,
  ForecastAccuracyResponse,
  ForecastResponse,
  HealthResponse,
  ImpactResponse,
  ModelOverviewResponse,
  OperationalReading,
  QualityResponse,
  RetrainResponse,
  SensorReading,
  TwinState,
  WaterEvent,
} from "./types";

const configuredBase = (import.meta.env.VITE_API_URL as string | undefined)?.trim() ?? "";
const BASE_URL =
  configuredBase ||
  (import.meta.env.DEV ? "http://127.0.0.1:8000" : "");
const TIMEOUT_MS = 8000;

let activeFacilityId: number = FACILITY_ID;

export function setActiveFacilityId(id: number): void {
  activeFacilityId = id;
}

export function getActiveFacilityId(): number {
  return activeFacilityId;
}

export class ApiNetworkError extends Error {
  constructor() {
    super("Network error or timeout");
    this.name = "ApiNetworkError";
  }
}

async function req(
  path: string,
  init: RequestInit = {},
  signal?: AbortSignal,
): Promise<Response> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), TIMEOUT_MS);
  const onOuterAbort = () => controller.abort();
  signal?.addEventListener("abort", onOuterAbort, { once: true });
  try {
    return await fetch(`${BASE_URL}/api${path}`, { ...init, signal: controller.signal });
  } catch {
    throw new ApiNetworkError();
  } finally {
    clearTimeout(timeoutId);
    signal?.removeEventListener("abort", onOuterAbort);
  }
}

async function get<T>(path: string, signal?: AbortSignal): Promise<T | null> {
  const response = await req(path, {}, signal);
  if (!response.ok) return null;
  return (await response.json()) as T;
}

async function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T | null> {
  const response = await req(
    path,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
    signal,
  );
  if (!response.ok) return null;
  return (await response.json()) as T;
}

export const api = {
  facilities: (signal?: AbortSignal) => get<Facility[]>("/facilities", signal),
  createFacility: (
    name: string,
    location: string,
    coolingCapacityMw: number,
    signal?: AbortSignal,
  ) =>
    post<Facility>(
      "/facilities",
      { name, location, cooling_capacity_mw: coolingCapacityMw },
      signal,
    ),
  latestSensor: (signal?: AbortSignal) =>
    get<SensorReading>(`/sensors/latest?facility_id=${activeFacilityId}`, signal),
  latestOperations: (signal?: AbortSignal) =>
    get<OperationalReading>(`/operations/latest?facility_id=${activeFacilityId}`, signal),
  operationsHistory: (limit = 120, signal?: AbortSignal) =>
    get<OperationalReading[]>(`/operations/history?facility_id=${activeFacilityId}&limit=${limit}`, signal),
  sensorsHistory: (limit = 120, signal?: AbortSignal) =>
    get<SensorReading[]>(`/sensors/history?facility_id=${activeFacilityId}&limit=${limit}`, signal),
  waterQuality: (signal?: AbortSignal) =>
    get<QualityResponse>(`/water-quality/current?facility_id=${activeFacilityId}`, signal),
  decision: (signal?: AbortSignal) =>
    get<DecisionResponse>(`/water-quality/decision/current?facility_id=${activeFacilityId}`, signal),
  evaluateDecision: (signal?: AbortSignal) =>
    post<DecisionResponse>("/water-quality/decision/evaluate", { facility_id: activeFacilityId }, signal),
  forecast: (signal?: AbortSignal) =>
    get<ForecastResponse>(`/forecast/demand?facility_id=${activeFacilityId}`, signal),
  forecastAccuracy: (signal?: AbortSignal) =>
    get<ForecastAccuracyResponse>(`/forecast/accuracy?facility_id=${activeFacilityId}&hours=48`, signal),
  models: (signal?: AbortSignal) => get<ModelOverviewResponse>(`/models`, signal),
  retrainModel: (signal?: AbortSignal) => post<RetrainResponse>("/models/retrain", {}, signal),
  metrics: (signal?: AbortSignal) =>
    get<ImpactResponse>(`/metrics/impact?facility_id=${activeFacilityId}&hours=24`, signal),
  twin: (signal?: AbortSignal) =>
    get<TwinState>(`/twin?facility_id=${activeFacilityId}`, signal),
  events: (limit = 60, signal?: AbortSignal) =>
    get<WaterEvent[]>(`/events?facility_id=${activeFacilityId}&limit=${limit}`, signal),
  baseline: (signal?: AbortSignal) => get<BaselineResponse>("/metrics/baseline", signal),
  scenarios: (signal?: AbortSignal) =>
    get<{ facility_id: number; scenario: string }>(
      `/simulator/control?facility_id=${activeFacilityId}`,
      signal,
    ),
  setScenario: (scenario: string, signal?: AbortSignal) =>
    post<{ facility_id: number; scenario: string }>(
      "/simulator/control",
      { facility_id: activeFacilityId, scenario },
      signal,
    ),
  health: (signal?: AbortSignal) => get<HealthResponse>("/health", signal),
};