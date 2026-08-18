import { useMemo } from "react";
import type { DharanetraData } from "../useDharanetraData";
import { analyze } from "../verdict";
import { AtAGlance } from "./AtAGlance";
import { KpiCard } from "./KpiCard";
import { QualityTrend } from "./QualityTrend";
import { ScenarioControl } from "./ScenarioControl";
import { UpdatedAgo } from "./UpdatedAgo";
import { WindowSelector } from "./WindowSelector";

function bandTone(band: string | undefined): "green" | "amber" | "red" {
  if (band === "SAFE") return "green";
  if (band === "TREATMENT") return "amber";
  return "red";
}

function decisionTone(decision: string | undefined): "green" | "amber" | "red" | "blue" {
  if (decision === "REUSE") return "green";
  if (decision === "RO") return "amber";
  if (decision === "BLOCK") return "red";
  return "blue";
}

interface Delta {
  text: string;
  tone: "green" | "red" | "default";
}

function deltaChip(points: number[], goodWhen: "up" | "down"): Delta | null {
  if (points.length < 4) return null;
  const first = points[0];
  const last = points[points.length - 1];
  const diff = last - first;
  if (Math.abs(diff) < 1e-9 || Math.abs(first) < 1e-9) return null;
  const pct = Math.abs((diff / Math.abs(first)) * 100).toFixed(1);
  const up = diff > 0;
  const good = goodWhen === "up" ? up : !up;
  return { text: `${up ? "▲" : "▼"} ${pct}%`, tone: good ? "green" : "red" };
}

function spark(points: number[], count = 60): number[] {
  return points.length > count ? points.slice(-count) : points;
}

export function CommandCenter({
  data,
  onNavigate,
}: {
  data: DharanetraData;
  onNavigate: (tab: string) => void;
}) {
  const { operations, sensor, quality, decision, metrics, forecast, loading, facility, history, sensorHistory } =
    data;
  const stpShare = operations?.stp_water_available;
  const stpSupply = operations
    ? Math.round(operations.water_demand * (operations.stp_water_available / 100))
    : null;

  const glance = useMemo(() => analyze(data), [data]);

  const demandSeries = useMemo(() => history.map((row) => row.water_demand), [history]);
  const stpSeries = useMemo(() => history.map((row) => row.stp_water_available), [history]);
  const blowdownSeries = useMemo(
    () => sensorHistory.map((row) => row.blowdown_rate),
    [sensorHistory],
  );

  return (
    <div className="panel-grid">
      <AtAGlance verdict={glance.verdict} items={glance.items} onNavigate={onNavigate} />

      <div className="panel panel-wide">
        <div className="panel-header">
          <span className="panel-title-group">
            Command Center — {facility?.name ?? "…"}
            <UpdatedAgo at={data.updatedAt.operations} />
          </span>
          <ScenarioControl current={data.scenario} onChange={data.setScenario} />
        </div>
        <div className="kpi-grid">
          <KpiCard
            label="Current water demand"
            value={operations ? operations.water_demand.toFixed(0) : "—"}
            unit="L/min"
            tone="blue"
            tip="Water demand"
            sub={`cooling load ${operations ? operations.cooling_load.toFixed(0) : "—"}%`}
            loading={loading}
            delta={deltaChip(demandSeries, "down")}
            spark={spark(demandSeries)}
          />
          <KpiCard
            label="STP reclaimed supply"
            value={stpShare !== undefined ? stpShare.toFixed(0) : "—"}
            unit="%"
            tone="green"
            tip="STP reclaimed supply"
            sub={stpSupply !== null ? `${stpSupply} L/min from reclaimed water` : undefined}
            loading={loading}
            delta={deltaChip(stpSeries, "up")}
            spark={spark(stpSeries)}
          />
          <KpiCard
            label="Water quality score"
            value={quality ? quality.score.toFixed(0) : "—"}
            unit="/100"
            tone={bandTone(quality?.band)}
            tip="Water quality score"
            sub={quality?.band ?? "no data"}
            loading={loading}
          />
          <KpiCard
            label="Decision"
            value={decision?.decision ?? "—"}
            tone={decisionTone(decision?.decision)}
            tip="Decision"
            sub={decision ? `confidence ${(decision.confidence * 100).toFixed(0)}%` : undefined}
            loading={loading}
          />
          <KpiCard
            label="Freshwater reduction (24h)"
            value={metrics ? metrics.freshwater_reduction_pct.toFixed(1) : "—"}
            unit="%"
            tone="green"
            tip="Freshwater reduction"
            loading={loading}
          />
          <KpiCard
            label="WUE (total water)"
            value={metrics?.wue_total_l_per_kwh != null ? metrics.wue_total_l_per_kwh.toFixed(3) : "—"}
            unit="L/kWh"
            tip="WUE"
            sub={
              metrics?.wue_freshwater_l_per_kwh != null
                ? `freshwater-only ${metrics.wue_freshwater_l_per_kwh.toFixed(3)} L/kWh`
                : undefined
            }
            loading={loading}
          />
          <KpiCard
            label="Blowdown"
            value={sensor ? sensor.blowdown_rate.toFixed(0) : "—"}
            unit="L/min"
            tone="amber"
            tip="Blowdown"
            sub={sensor ? `TDS ${sensor.tds.toFixed(0)} ppm · ORP ${sensor.orp.toFixed(0)} mV` : undefined}
            loading={loading}
            delta={deltaChip(blowdownSeries, "down")}
            spark={spark(blowdownSeries)}
          />
          <KpiCard
            label="Forecast (30 min)"
            value={forecast ? forecast.predicted_water_demand.toFixed(0) : "—"}
            unit="L/min"
            tip="Forecast (30 min)"
            sub={forecast ? `model ${forecast.model_version}` : "model not loaded"}
            loading={loading}
          />
        </div>
      </div>

      <div className="panel panel-wide">
        <div className="panel-header">
          <span className="panel-title-group">
            Water quality trend — TDS &amp; blowdown
            <UpdatedAgo at={data.updatedAt.sensorHistory} />
          </span>
          <WindowSelector value={data.historyLimit} onChange={data.setHistoryLimit} />
        </div>
        <QualityTrend readings={sensorHistory} />
      </div>

      {(data.apiDown || !sensor || !operations) && (
        <div className="notice">
          {data.apiDown
            ? "API unreachable — polling with backoff; data shown is the last good snapshot."
            : "No live telemetry yet — start the API and the sensor simulator."}
        </div>
      )}
    </div>
  );
}
