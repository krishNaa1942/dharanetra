import type { DharanetraData } from "./useDharanetraData";

export type VerdictLevel = "all-good" | "caution" | "action" | "offline";

export interface AttentionItem {
  id: string;
  severity: "caution" | "action";
  text: string;
  target: string;
}

export interface Verdict {
  level: VerdictLevel;
  title: string;
  detail: string;
  action: string;
  target: string | null;
}

export interface VerdictResult {
  verdict: Verdict;
  items: AttentionItem[];
}

export function analyze(data: DharanetraData): VerdictResult {
  const items: AttentionItem[] = [];
  const twin = data.twin;
  const balance = twin?.water_balance;

  if (data.apiDown) {
    return {
      verdict: {
        level: "offline",
        title: "Systems unreachable",
        detail: "The dashboard can't reach the plant backend. Showing the last good snapshot.",
        action: "Check that the API is running, then wait for the automatic retry.",
        target: null,
      },
      items,
    };
  }

  if (!data.streaming && !data.sensor) {
    return {
      verdict: {
        level: "offline",
        title: "Waiting for telemetry",
        detail: "No live sensor data yet — the plant is not talking to the dashboard.",
        action:
          "Start the simulator: python -m simulator.sensor_simulator --api-url http://127.0.0.1:8000",
        target: null,
      },
      items,
    };
  }

  if (!data.streaming && data.sensor) {
    items.push({
      id: "stale",
      severity: "caution",
      text: "Telemetry stalled — last readings are getting old. Is the simulator still running?",
      target: "Command Center",
    });
  }

  if (twin?.tds.status === "RISING") {
    items.push({
      id: "tds",
      severity: "action",
      text: `Dissolved minerals (TDS ${twin.tds.measured_latest?.toFixed(0) ?? "?"} ppm) are climbing above the safe equilibrium — scaling risk is building. Increase blowdown or treat the water.`,
      target: "Digital Twin",
    });
  } else if (twin?.tds.status === "FALLING") {
    items.push({
      id: "tds-low",
      severity: "caution",
      text: "Mineral levels are below the target — the loop is under-cycled, so more reclaimed water can be reused safely.",
      target: "Digital Twin",
    });
  }

  if (balance?.status === "SHORTFALL") {
    items.push({
      id: "makeup",
      severity: "action",
      text: `Freshwater can't cover the gap to demand (short by ${balance.uncovered_lpm?.toFixed(0) ?? "?"} L/min). Increase reclaimed supply or reduce load.`,
      target: "Digital Twin",
    });
  }

  if (data.accuracy?.summary.water_demand.status === "DRIFT") {
    items.push({
      id: "drift",
      severity: "action",
      text: "The AI forecast is drifting from reality — retrain the model on newer data.",
      target: "AI Forecast",
    });
  }

  if (data.health?.model_input_drift.status === "DRIFT") {
    const flagged = data.health.model_input_drift.flagged[0];
    items.push({
      id: "input-drift",
      severity: "caution",
      text: `The AI's inputs look different from what it was trained on (${flagged ? `${flagged.feature} is ${flagged.z_score.toFixed(0)}σ off` : "several features shifted"}). Treat forecasts with caution until the model is retrained.`,
      target: "AI Forecast",
    });
  }

  const band = data.quality?.band;
  if (band === "UNSAFE" || band === "HIGH_RISK" || data.decision?.decision === "BLOCK") {
    items.push({
      id: "quality",
      severity: "action",
      text: `Water quality is in a ${(band ?? "unsafe").toLowerCase()} state — reuse is blocked until it recovers.`,
      target: "Water Quality",
    });
  } else if (band === "TREATMENT") {
    items.push({
      id: "quality-mid",
      severity: "caution",
      text: "Water quality needs attention — running the treatment step is recommended.",
      target: "Water Quality",
    });
  }

  const worst = items.find((item) => item.severity === "action");
  if (worst) {
    return {
      verdict: {
        level: "action",
        title: "Action needed",
        detail: worst.text,
        action: "Open the flagged view to see details and what to do.",
        target: worst.target,
      },
      items,
    };
  }

  const anyCaution = items.find((item) => item.severity === "caution");
  if (anyCaution) {
    return {
      verdict: {
        level: "caution",
        title: "Watch closely",
        detail: anyCaution.text,
        action: "Review the flagged items below.",
        target: anyCaution.target,
      },
      items,
    };
  }

  const reuse = data.metrics?.reuse_rate_pct;
  return {
    verdict: {
      level: "all-good",
      title: "All good",
      detail:
        reuse != null
          ? `Water quality is safe and the loop is reusing ${reuse.toFixed(0)}% of its water — fresh water savings on track.`
          : "Water quality is safe and the loop is running normally.",
      action: "Nothing needs your attention right now.",
      target: null,
    },
    items,
  };
}
