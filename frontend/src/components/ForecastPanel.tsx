import { useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { ForecastAccuracyMetric } from "../types";
import type { DharanetraData } from "../useDharanetraData";
import { STATUS_LABELS } from "../glossary";
import { RetrainControl } from "./RetrainControl";
import { Tip } from "./Tip";
import { UpdatedAgo } from "./UpdatedAgo";
import { WindowSelector } from "./WindowSelector";

const STATUS_TONE: Record<string, string> = {
  OK: "#2dd4bf",
  DRIFT: "#f87171",
  INSUFFICIENT_DATA: "#64748b",
  UNMONITORED: "#64748b",
};

function header() {
  return {
    contentStyle: { background: "#0f172a", border: "1px solid #334155", borderRadius: 8 },
    labelStyle: { color: "#e2e8f0" },
  };
}

export function ForecastPanel({ data }: { data: DharanetraData }) {
  const { accuracy, forecast, models, retrainModel } = data;
  const [windowMinutes, setWindowMinutes] = useState(1440);
  const servingVersion = models?.current?.model_version ?? forecast?.model_version ?? "not loaded";
  const metric: ForecastAccuracyMetric | null = accuracy?.summary.water_demand ?? null;
  const cutoff = data.now - windowMinutes * 60_000;
  const points = (accuracy?.verified ?? [])
    .filter((point) => new Date(point.as_of).getTime() >= cutoff)
    .slice(-48)
    .map((point) => ({
      time: new Date(point.as_of).toLocaleTimeString([], { hour12: false }),
      predicted: point.predicted_water_demand,
      actual: point.actual_water_demand,
      predictedLow: point.predicted_water_demand_low,
      predictedHigh: point.predicted_water_demand_high,
    }));
  const statusTone = metric ? STATUS_TONE[metric.status] ?? "#64748b" : "#64748b";
  const interval = forecast?.intervals?.water_demand_30 ?? null;
  const horizons = forecast?.horizons ?? null;
  const importance = forecast?.feature_importance?.water_demand ?? [];
  const topFeatures = importance.slice(0, 5);
  const maxImportance = topFeatures[0]?.importance ?? 1;
  const persistence30 = forecast?.baseline_persistence?.water_demand?.["30"]?.mae ?? null;
  const hasBand = points.some((point) => point.predictedLow != null || point.predictedHigh != null);

  return (
    <div className="panel-grid">
      <div className="panel panel-wide">
        <div className="panel-header">
          <span className="panel-title-group">
            AI forecast accuracy — what the model predicted vs what happened
            <UpdatedAgo at={data.updatedAt.accuracy} label={`model ${forecast?.model_version ?? "not loaded"}`} />
          </span>
          <WindowSelector value={windowMinutes} onChange={setWindowMinutes} />
        </div>
        <div className="chart-box">
          {points.length === 0 ? (
            <p className="empty-hint">
              No verified forecasts yet — the model needs about 30 minutes of live telemetry to score its
              predictions. It then compares each prediction with what actually happened 30 minutes later.
            </p>
          ) : (
            <ResponsiveContainer width="100%" height={260}>
              <ComposedChart data={points} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="time" stroke="#64748b" tick={{ fontSize: 11 }} />
                <YAxis stroke="#64748b" tick={{ fontSize: 11 }} unit=" L/min" width={70} />
                <Tooltip {...header()} />
                {hasBand && (
                  <Area
                    dataKey="predictedLow"
                    stroke="none"
                    fill="#38bdf8"
                    fillOpacity={0.12}
                    name="80% band (low)"
                  />
                )}
                {hasBand && (
                  <Area
                    dataKey="predictedHigh"
                    stroke="none"
                    fill="#38bdf8"
                    fillOpacity={0.12}
                    name="80% band (high)"
                  />
                )}
                <Line type="monotone" dataKey="predicted" stroke="#38bdf8" strokeWidth={2} strokeDasharray="5 4" dot={false} name="predicted" />
                <Line type="monotone" dataKey="actual" stroke="#2dd4bf" strokeWidth={2} dot={false} name="actual" />
              </ComposedChart>
            </ResponsiveContainer>
          )}
        </div>
        {hasBand && (
          <p className="chart-note">Shaded region: the model's 80% prediction band per forecast point.</p>
        )}
        {horizons && horizons.length > 0 && (
          <div className="horizon-chips">
            <span className="horizon-label">Multi-horizon water demand</span>
            {horizons.map((entry) => (
              <span className="horizon-chip" key={entry.minutes}>
                {entry.minutes} min → {entry.predicted_water_demand.toFixed(0)} L/min
                {entry.low != null && entry.high != null && (
                  <span className="horizon-chip-range">
                    {" "}
                    [{entry.low.toFixed(0)}–{entry.high.toFixed(0)}]
                  </span>
                )}
              </span>
            ))}
          </div>
        )}
      </div>

      <div className="panel">
        <div className="panel-header">
          <span>Forecast details</span>
        </div>
        <table className="kv-table">
          <tbody>
            <tr>
              <td>
                Predicted water demand <Tip term="Forecast (30 min)" />
              </td>
              <td>{forecast ? `${forecast.predicted_water_demand.toFixed(0)} L/min` : "—"}</td>
            </tr>
            {interval && interval.low != null && interval.high != null && (
              <tr>
                <td>
                  80% prediction band <Tip term="Prediction interval" />
                </td>
                <td>
                  {interval.low.toFixed(0)} – {interval.high.toFixed(0)} L/min
                </td>
              </tr>
            )}
            <tr>
              <td>
                Predicted cooling load <Tip term="Cooling load" />
              </td>
              <td>{forecast ? `${forecast.predicted_cooling_load.toFixed(1)}%` : "—"}</td>
            </tr>
            <tr>
              <td>
                Predicted blowdown <Tip term="Blowdown" />
              </td>
              <td>{forecast ? `${forecast.predicted_blowdown.toFixed(1)} L/min` : "—"}</td>
            </tr>
            <tr>
              <td>
                Model test R² (demand) <Tip term="R²" />
              </td>
              <td>{forecast?.metrics?.water_demand?.r2 ?? "—"}</td>
            </tr>
            <tr>
              <td>
                Training error <Tip term="MAE" />
              </td>
              <td>{metric?.training_mae != null ? `${metric.training_mae} L/min` : "—"}</td>
            </tr>
            <tr>
              <td>
                Live error (verified) <Tip term="MAE" />
              </td>
              <td>{metric?.mae != null ? `${metric.mae.toFixed(1)} L/min (${metric.samples} pairs)` : "—"}</td>
            </tr>
            <tr>
              <td>
                vs repeat-last-value <Tip term="Persistence baseline" />
              </td>
              <td>
                {persistence30 != null
                  ? `${persistence30.toFixed(1)} L/min ${metric?.mae != null && metric.mae < persistence30 ? "— model wins" : ""}`
                  : "—"}
              </td>
            </tr>
            <tr>
              <td>
                Model status <Tip term="Model drift" />
              </td>
              <td>
                <span style={{ color: statusTone, fontWeight: 600 }}>
                  {metric ? STATUS_LABELS[metric.status] ?? metric.status : "—"}
                </span>
              </td>
            </tr>
            <tr>
              <td>Serving model</td>
              <td>{servingVersion}</td>
            </tr>
          </tbody>
        </table>
        {topFeatures.length > 0 && (
          <div className="feature-importance">
            <div className="feature-importance-title">What the model leans on most (demand)</div>
            {topFeatures.map((item) => (
              <div className="feature-bar-row" key={item.feature}>
                <span className="feature-bar-name">{item.feature}</span>
                <span className="feature-bar-track">
                  <span
                    className="feature-bar-fill"
                    style={{ width: `${(item.importance / maxImportance) * 100}%` }}
                  />
                </span>
                <span className="feature-bar-value">{item.importance.toFixed(3)}</span>
              </div>
            ))}
          </div>
        )}
        <div style={{ marginTop: 12 }}>
          <RetrainControl onRetrain={retrainModel} />
        </div>
      </div>
    </div>
  );
}