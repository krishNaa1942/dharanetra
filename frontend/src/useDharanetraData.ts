import { useCallback, useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import { api, ApiNetworkError, getActiveFacilityId, setActiveFacilityId } from "./api";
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

const BASE_INTERVAL_MS = 5_000;
const MAX_INTERVAL_MS = 60_000;
const STREAM_STALE_MS = Number(import.meta.env.VITE_STREAM_STALE_MS ?? 45_000);

export const HISTORY_POINTS_PER_MINUTE = 12;

type SliceKey =
  | "sensor"
  | "operations"
  | "history"
  | "sensorHistory"
  | "quality"
  | "decision"
  | "forecast"
  | "accuracy"
  | "models"
  | "health"
  | "metrics"
  | "events"
  | "twin"
  | "baseline"
  | "scenario"
  | "facilities";

type FetchFn = (signal?: AbortSignal) => Promise<unknown | null>;

interface SliceState {
  data: unknown | null;
  updatedAt: number | null;
  error: boolean;
  loading: boolean;
}

const SLICES: SliceKey[] = [
  "sensor",
  "operations",
  "history",
  "sensorHistory",
  "quality",
  "decision",
  "forecast",
  "accuracy",
  "models",
  "health",
  "metrics",
  "events",
  "twin",
  "baseline",
  "scenario",
  "facilities",
];

const INTERVALS: Record<SliceKey, number> = {
  sensor: 5_000,
  operations: 5_000,
  history: 15_000,
  sensorHistory: 15_000,
  quality: 5_000,
  decision: 15_000,
  forecast: 15_000,
  accuracy: 30_000,
  models: 30_000,
  health: 60_000,
  metrics: 15_000,
  events: 10_000,
  twin: 30_000,
  baseline: 60_000,
  scenario: 10_000,
  facilities: 60_000,
};

export interface DharanetraData {
  sensor: SensorReading | null;
  operations: OperationalReading | null;
  history: OperationalReading[];
  sensorHistory: SensorReading[];
  quality: QualityResponse | null;
  decision: DecisionResponse | null;
  forecast: ForecastResponse | null;
  accuracy: ForecastAccuracyResponse | null;
  models: ModelOverviewResponse | null;
  health: HealthResponse | null;
  metrics: ImpactResponse | null;
  events: WaterEvent[];
  twin: TwinState | null;
  baseline: BaselineResponse | null;
  scenario: string | null;
  facilities: Facility[];
  facility: Facility | null;
  now: number;
  apiDown: boolean;
  loading: boolean;
  streaming: boolean;
  updatedAt: Record<SliceKey, number | null>;
  setScenario: (scenario: string) => Promise<boolean>;
  selectFacility: (id: number) => void;
  createFacility: (name: string, location: string, coolingMw: number) => Promise<boolean>;
  retrainModel: () => Promise<RetrainResponse | null>;
  historyLimit: number;
  setHistoryLimit: (minutes: number) => void;
  refresh: () => void;
}

function initialSlices(): Record<SliceKey, SliceState> {
  return Object.fromEntries(SLICES.map((key) => [key, { data: null, updatedAt: null, error: false, loading: true }])) as Record<SliceKey, SliceState>;
}

function fetchBuilders(
  historyLimitRef: MutableRefObject<number>,
): Record<SliceKey, FetchFn> {
  return {
    sensor: api.latestSensor,
    operations: api.latestOperations,
    history: (signal) =>
      api.operationsHistory(historyLimitRef.current * HISTORY_POINTS_PER_MINUTE, signal),
    sensorHistory: (signal) =>
      api.sensorsHistory(historyLimitRef.current * HISTORY_POINTS_PER_MINUTE, signal),
    quality: api.waterQuality,
    decision: api.decision,
    forecast: api.forecast,
    accuracy: api.forecastAccuracy,
    models: api.models,
    health: api.health,
    metrics: api.metrics,
    events: (signal) => api.events(60, signal),
    twin: api.twin,
    baseline: api.baseline,
    scenario: api.scenarios,
    facilities: api.facilities,
  };
}

export function useDharanetraData(): DharanetraData {
  const [slices, setSlices] = useState<Record<SliceKey, SliceState>>(initialSlices);
  const [tick, setTick] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [selectedId, setSelectedId] = useState<number>(() => getActiveFacilityId());
  const refresh = useCallback(() => setTick((value) => value + 1), []);

  useEffect(() => {
    const handle = window.setInterval(() => setNow(Date.now()), 5_000);
    return () => window.clearInterval(handle);
  }, []);

  const delayRef = useRef(BASE_INTERVAL_MS);
  const pendingRef = useRef<Promise<void> | null>(null);
  const lastFetchRef = useRef<Record<SliceKey, number>>(
    Object.fromEntries(SLICES.map((key) => [key, 0])) as Record<SliceKey, number>,
  );
  const [historyLimit, setHistoryLimitState] = useState<number>(60);
  const historyLimitRef = useRef<number>(60);
  const setHistoryLimit = useCallback(
    (minutes: number) => {
      historyLimitRef.current = minutes;
      setHistoryLimitState(minutes);
      refresh();
    },
    [refresh],
  );

  const runOnce = useCallback(async () => {
    if (pendingRef.current) return pendingRef.current;
    const controller = new AbortController();
    pendingRef.current = (async () => {
      const now = Date.now();
      const due = SLICES.filter((key) => now - lastFetchRef.current[key] >= INTERVALS[key]);
      const started: Record<SliceKey, number> = { ...lastFetchRef.current };
      for (const key of due) started[key] = now;
      lastFetchRef.current = started;

      const results = await Promise.all(
        due.map(async (key) => {
          try {
            return { key, value: await fetchBuilders(historyLimitRef)[key](controller.signal), error: null as unknown };
          } catch (error) {
            return { key, value: null as unknown, error };
          }
        }),
      );

      const anySuccess = results.some((result) => result.error === null);
      setSlices((prev) => {
        const next = { ...prev };
        for (const result of results) {
          if (result.error === null) {
            next[result.key] = { data: result.value, updatedAt: Date.now(), error: false, loading: false };
          } else {
            next[result.key] = {
              ...prev[result.key],
              error: result.error instanceof ApiNetworkError,
              loading: false,
            };
          }
        }
        return next;
      });

      delayRef.current = anySuccess
        ? BASE_INTERVAL_MS
        : Math.min(delayRef.current * 2, MAX_INTERVAL_MS);
    })().finally(() => {
      pendingRef.current = null;
    });
    return pendingRef.current;
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timeoutId: number | undefined;

    const cycle = async () => {
      if (cancelled || document.hidden || !navigator.onLine) return;
      await runOnce();
      if (cancelled) return;
      timeoutId = window.setTimeout(cycle, delayRef.current);
    };

    const onVisibility = () => {
      if (!document.hidden && navigator.onLine) {
        clearTimeout(timeoutId);
        timeoutId = undefined;
        void cycle();
      }
    };
    const onOnline = onVisibility;
    const onOffline = () => {
      clearTimeout(timeoutId);
      timeoutId = undefined;
    };

    void cycle();
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      cancelled = true;
      clearTimeout(timeoutId);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, [runOnce, tick]);

  const setScenario = useCallback(
    async (scenario: string): Promise<boolean> => {
      try {
        const response = await api.setScenario(scenario);
        if (!response) return false;
        refresh();
        return true;
      } catch {
        return false;
      }
    },
    [refresh],
  );

  const retrainModel = useCallback(async (): Promise<RetrainResponse | null> => {
    try {
      const response = await api.retrainModel();
      if (!response) return null;
      refresh();
      return response;
    } catch {
      return null;
    }
  }, [refresh]);

  const selectFacility = useCallback((id: number) => {
    setActiveFacilityId(id);
    setSelectedId(id);
    refresh();
  }, [refresh]);

  const createFacility = useCallback(
    async (name: string, location: string, coolingMw: number): Promise<boolean> => {
      try {
        const created = await api.createFacility(name, location, coolingMw);
        if (!created) return false;
        await selectFacility(created.id);
        refresh();
        return true;
      } catch {
        return false;
      }
    },
    [refresh, selectFacility],
  );

  const values = SLICES.reduce(
    (acc, key) => {
      const value = slices[key].data ?? null;
      acc[key] =
        key === "history" || key === "sensorHistory" || key === "events" || key === "facilities"
          ? (value ?? [])
          : value;
      return acc;
    },
    {} as Record<SliceKey, unknown>,
  );

  const facilities = (values.facilities as Facility[]) ?? [];
  const facility = facilities.find((item) => item.id === selectedId) ?? facilities[0] ?? null;
  const anyError = SLICES.some((key) => slices[key].error);
  const loading = SLICES.some((key) => slices[key].loading);
  const sensorUpdated = slices.sensor.updatedAt;
  const streaming = !anyError && sensorUpdated !== null && now - sensorUpdated < STREAM_STALE_MS;

  return {
    ...(values as Omit<DharanetraData, "apiDown" | "loading" | "streaming" | "updatedAt" | "facility" | "setScenario" | "selectFacility" | "createFacility" | "retrainModel" | "refresh">),
    apiDown: anyError,
    loading,
    streaming,
    updatedAt: Object.fromEntries(SLICES.map((key) => [key, slices[key].updatedAt])) as Record<SliceKey, number | null>,
    facility,
    now,
    setScenario,
    selectFacility,
    createFacility,
    retrainModel,
    historyLimit,
    setHistoryLimit,
    refresh,
  };
}