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

/* ─── constants ─────────────────────────────────────────────────────────── */

const STATUS_TONE: Record<string, string> = {
  OK: "var(--ok)",
  DRIFT: "var(--danger)",
  INSUFFICIENT_DATA: "var(--muted)",
  UNMONITORED: "var(--muted)",
};

const WINDOW_OPTIONS = [
  { minutes: 60,   label: "1 h" },
  { minutes: 360,  label: "6 h" },
  { minutes: 1440, label: "24 h" },
];

/* ─── tooltip ───────────────────────────────────────────────────────────── */

const TOOLTIP_STYLE = {
  contentStyle: {
    background: "rgba(7, 13, 26, 0.95)",
    border: "1px solid rgba(56, 80, 120, 0.45)",
    borderRadius: 10,
    boxShadow: "0 12px 40px rgba(0,0,0,0.6)",
    fontSize: 12,
    fontFamily: "'JetBrains Mono', monospace",
  },
  labelStyle: { color: "#b8cce4", fontWeight: 600, marginBottom: 4 },
  itemStyle: { color: "#e8f0fc" },
};

/* ─── small sub-components ──────────────────────────────────────────────── */

function WindowPills({
  value,
  onChange,
}: {
  value: number;
  onChange: (v: number) => void;
}) {
  return (
    <div style={{ display: "flex", gap: 4 }}>
      {WINDOW_OPTIONS.map((o) => (
        <button
          key={o.minutes}
          onClick={() => onChange(o.minutes)}
          style={{
            background: value === o.minutes ? "rgba(34,211,238,0.12)" : "transparent",
            color: value === o.minutes ? "var(--accent)" : "var(--muted)",
            border: `1px solid ${value === o.minutes ? "rgba(34,211,238,0.4)" : "rgba(56,80,120,0.3)"}`,
            borderRadius: 8,
            padding: "4px 10px",
            fontSize: 11,
            fontWeight: 600,
            cursor: "pointer",
            fontFamily: "var(--sans)",
            transition: "all 150ms",
          }}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function StatChip({
  label,
  value,
  color,
  tip,
}: {
  label: string;
  value: string;
  color?: string;
  tip?: string;
}) {
  return (
    <div
      style={{
        background: "var(--glass-2)",
        border: "1px solid var(--border-soft)",
        borderRadius: 12,
        padding: "12px 16px",
        display: "flex",
        flexDirection: "column",
        gap: 4,
        flex: "1 1 130px",
        minWidth: 110,
      }}
    >
      <span style={{ color: "var(--muted)", fontSize: 10, fontWeight: 600, letterSpacing: "0.8px", textTransform: "uppercase" }}>
        {label} {tip && <Tip term={tip} />}
      </span>
      <span
        style={{
          fontFamily: "var(--mono)",
          fontWeight: 800,
          fontSize: 20,
          color: color ?? "var(--text)",
          letterSpacing: "-0.5px",
        }}
      >
        {value}
      </span>
    </div>
  );
}

function HorizonCard({
  minutes,
  predicted,
  low,
  high,
}: {
  minutes: number;
  predicted: number;
  low?: number | null;
  high?: number | null;
}) {
  const band = low != null && high != null ? high - low : null;
  const uncertainty = band != null ? (band / (2 * predicted)) * 100 : null;
  return (
    <div
      style={{
        background: "var(--glass-2)",
        border: "1px solid var(--border-soft)",
        borderRadius: 12,
        padding: "14px 16px",
        display: "flex",
        flexDirection: "column",
        gap: 6,
        flex: "1 1 140px",
        minWidth: 120,
        transition: "border-color 200ms, transform 200ms",
      }}
      onMouseEnter={(e) => {
        (e.currentTarget as HTMLElement).style.transform = "translateY(-2px)";
        (e.currentTarget as HTMLElement).style.borderColor = "rgba(34,211,238,0.3)";
      }}
      onMouseLeave={(e) => {
        (e.currentTarget as HTMLElement).style.transform = "";
        (e.currentTarget as HTMLElement).style.borderColor = "";
      }}
    >
      <span
        style={{
          color: "var(--accent)",
          fontSize: 10,
          fontWeight: 700,
          letterSpacing: "1px",
          textTransform: "uppercase",
        }}
      >
        +{minutes} min
      </span>
      <span
        style={{
          fontFamily: "var(--mono)",
          fontWeight: 800,
          fontSize: 22,
          color: "var(--text)",
          lineHeight: 1,
        }}
      >
        {predicted.toFixed(0)}
        <span style={{ fontSize: 11, fontWeight: 400, color: "var(--muted)", marginLeft: 3 }}>
          L/min
        </span>
      </span>
      {low != null && high != null && (
        <span style={{ color: "var(--muted)", fontSize: 11 }}>
          [{low.toFixed(0)} – {high.toFixed(0)}]
          {uncertainty != null && (
            <span style={{ color: "var(--muted-2)", marginLeft: 4 }}>
              ±{uncertainty.toFixed(0)}%
            </span>
          )}
        </span>
      )}
    </div>
  );
}

/* ─── main component ────────────────────────────────────────────────────── */

export function ForecastPanel({ data }: { data: DharanetraData }) {
  const { accuracy, forecast, models, retrainModel } = data;
  const [windowMinutes, setWindowMinutes] = useState(1440);

  const servingVersion =
    models?.current?.model_version ?? forecast?.model_version ?? "not loaded";
  const metric: ForecastAccuracyMetric | null =
    accuracy?.summary.water_demand ?? null;
  const cutoff = data.now - windowMinutes * 60_000;

  const points = (accuracy?.verified ?? [])
    .filter((p) => new Date(p.as_of).getTime() >= cutoff)
    .slice(-48)
    .map((p) => ({
      time: new Date(p.as_of).toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit" }),
      predicted: p.predicted_water_demand,
      actual: p.actual_water_demand,
      low: p.predicted_water_demand_low,
      high: p.predicted_water_demand_high,
    }));

  const statusTone = metric ? (STATUS_TONE[metric.status] ?? "var(--muted)") : "var(--muted)";
  const statusLabel = metric ? (STATUS_LABELS[metric.status] ?? metric.status) : "—";
  const interval = forecast?.intervals?.water_demand_30 ?? null;
  const horizons = forecast?.horizons ?? null;
  const importance = (forecast?.feature_importance as Record<string, { feature: string; importance: number }[]> | undefined)?.water_demand ?? [];
  const topFeatures = importance.slice(0, 6);
  const maxImportance = topFeatures[0]?.importance ?? 1;
  const persistence30 = forecast?.baseline_persistence?.water_demand?.["30"]?.mae ?? null;
  const hasBand = points.some((p) => p.low != null || p.high != null);
  const modelWins =
    metric?.mae != null && persistence30 != null && metric.mae < persistence30;
  const improvement =
    modelWins && persistence30 && metric?.mae
      ? (((persistence30 - metric.mae) / persistence30) * 100).toFixed(0)
      : null;

  /* demand KPIs — used by HorizonCards below */

  return (
    <div className="panel-grid">
      {/* ── CHART PANEL ─────────────────────────────────────────────────── */}
      <div className="panel panel-wide">
        <div className="panel-header">
          <div className="panel-title-group">
            <span>Predicted vs Actual — water demand</span>
            <span className="panel-sub">
              Model: <code style={{ fontSize: 11 }}>{forecast?.model_version ?? "not loaded"}</code>
              {" · "}
              <UpdatedAgo at={data.updatedAt.accuracy} />
            </span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            {/* Model status badge */}
            {metric && (
              <span
                style={{
                  display: "inline-flex",
                  alignItems: "center",
                  gap: 5,
                  padding: "4px 10px",
                  borderRadius: 999,
                  border: `1px solid ${statusTone}`,
                  background: `${statusTone}18`,
                  color: statusTone,
                  fontSize: 10,
                  fontWeight: 700,
                  letterSpacing: "1px",
                }}
              >
                <span
                  style={{
                    width: 6,
                    height: 6,
                    borderRadius: "50%",
                    background: statusTone,
                    boxShadow: `0 0 6px ${statusTone}`,
                  }}
                />
                {statusLabel}
              </span>
            )}
            <WindowPills value={windowMinutes} onChange={setWindowMinutes} />
          </div>
        </div>

        {/* Chart */}
        <div className="chart-box">
          {points.length === 0 ? (
            <div className="empty-hint" style={{ padding: "60px 20px" }}>
              <div style={{ fontSize: 28, marginBottom: 10 }}>∿</div>
              <div style={{ fontWeight: 600, color: "var(--text-2)", marginBottom: 6 }}>
                No verified forecasts yet
              </div>
              <div style={{ color: "var(--muted)", fontSize: 12, maxWidth: 380, margin: "0 auto", lineHeight: 1.6 }}>
                The model needs ~30 minutes of live telemetry to score its predictions.
                It then compares each prediction with what actually happened 30 min later.
              </div>
            </div>
          ) : (
            <ResponsiveContainer width="100%" height={280}>
              <ComposedChart data={points} margin={{ top: 12, right: 20, bottom: 4, left: 0 }}>
                <defs>
                  <linearGradient id="bandGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.18} />
                    <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.04} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 4" stroke="rgba(100,140,200,0.08)" vertical={false} />
                <XAxis
                  dataKey="time"
                  stroke="transparent"
                  tick={{ fontSize: 10, fill: "var(--muted)", fontFamily: "var(--mono)" }}
                  tickLine={false}
                  axisLine={false}
                  interval="preserveStartEnd"
                />
                <YAxis
                  stroke="transparent"
                  tick={{ fontSize: 10, fill: "var(--muted)", fontFamily: "var(--mono)" }}
                  tickLine={false}
                  axisLine={false}
                  unit=" L/m"
                  width={64}
                />
                <Tooltip {...TOOLTIP_STYLE} />

                {/* Confidence band */}
                {hasBand && (
                  <Area
                    dataKey="high"
                    stroke="none"
                    fill="url(#bandGrad)"
                    fillOpacity={1}
                    name="80% band high"
                    legendType="none"
                  />
                )}
                {hasBand && (
                  <Area
                    dataKey="low"
                    stroke="none"
                    fill="var(--bg)"
                    fillOpacity={1}
                    name="80% band low"
                    legendType="none"
                  />
                )}

                {/* Predicted line — dashed cyan */}
                <Line
                  type="monotone"
                  dataKey="predicted"
                  stroke="#38bdf8"
                  strokeWidth={2}
                  strokeDasharray="6 4"
                  dot={false}
                  name="Predicted"
                  strokeOpacity={0.85}
                />
                {/* Actual line — solid teal */}
                <Line
                  type="monotone"
                  dataKey="actual"
                  stroke="#2dd4bf"
                  strokeWidth={2.5}
                  dot={false}
                  name="Actual"
                />
              </ComposedChart>
            </ResponsiveContainer>
          )}
        </div>

        {/* Legend + band note */}
        <div style={{ display: "flex", alignItems: "center", gap: 20, marginTop: 8, flexWrap: "wrap" }}>
          <div style={{ display: "flex", gap: 14 }}>
            <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, color: "var(--muted)" }}>
              <svg width="20" height="3"><line x1="0" y1="1.5" x2="20" y2="1.5" stroke="#38bdf8" strokeWidth="2" strokeDasharray="5 3" /></svg>
              Predicted
            </span>
            <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, color: "var(--muted)" }}>
              <svg width="20" height="3"><line x1="0" y1="1.5" x2="20" y2="1.5" stroke="#2dd4bf" strokeWidth="2.5" /></svg>
              Actual
            </span>
            {hasBand && (
              <span style={{ display: "flex", alignItems: "center", gap: 5, fontSize: 11, color: "var(--muted)" }}>
                <svg width="14" height="12"><rect width="14" height="12" fill="#38bdf8" fillOpacity={0.18} rx="2" /></svg>
                80% band
              </span>
            )}
          </div>
          {modelWins && improvement && (
            <span style={{ marginLeft: "auto", color: "var(--ok)", fontSize: 11, fontWeight: 600 }}>
              ✓ model beats naive baseline by {improvement}%
            </span>
          )}
        </div>

        {/* Multi-horizon cards */}
        {horizons && horizons.length > 0 && (
          <div style={{ marginTop: 20 }}>
            <div
              style={{
                fontSize: 11,
                color: "var(--muted)",
                fontWeight: 600,
                letterSpacing: "0.8px",
                textTransform: "uppercase",
                marginBottom: 10,
              }}
            >
              Multi-horizon water demand forecast
            </div>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
              {horizons.map((h) => (
                <HorizonCard
                  key={h.minutes}
                  minutes={h.minutes}
                  predicted={h.predicted_water_demand}
                  low={h.low}
                  high={h.high}
                />
              ))}
            </div>
          </div>
        )}
      </div>

      {/* ── STATS + FEATURE IMPORTANCE PANEL ─────────────────────────────── */}
      <div className="panel" style={{ display: "flex", flexDirection: "column", gap: 0 }}>
        <div className="panel-header">
          <span>Model performance</span>
          <span
            style={{
              fontSize: 10,
              color: "var(--muted)",
              fontFamily: "var(--mono)",
              background: "rgba(100,140,200,0.08)",
              padding: "3px 8px",
              borderRadius: 6,
            }}
          >
            {servingVersion}
          </span>
        </div>

        {/* Stat chips row */}
        <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginBottom: 20 }}>
          <StatChip
            label="Next 30 min"
            value={forecast ? `${forecast.predicted_water_demand.toFixed(0)} L/m` : "—"}
            color="var(--accent)"
            tip="Forecast (30 min)"
          />
          <StatChip
            label="Cooling load"
            value={forecast ? `${forecast.predicted_cooling_load.toFixed(1)}%` : "—"}
            tip="Cooling load"
          />
          <StatChip
            label="Live MAE"
            value={metric?.mae != null ? `${metric.mae.toFixed(1)} L/m` : "—"}
            color={metric?.mae != null && persistence30 != null && metric.mae < persistence30 ? "var(--ok)" : undefined}
            tip="MAE"
          />
          <StatChip
            label="R² (test)"
            value={
              forecast?.metrics?.water_demand?.r2 != null
                ? String(forecast.metrics.water_demand.r2)
                : "—"
            }
            color="var(--violet)"
            tip="R²"
          />
        </div>

        {/* KV details */}
        <table className="kv-table" style={{ marginBottom: 16 }}>
          <tbody>
            {interval?.low != null && interval?.high != null && (
              <tr>
                <td>
                  80% band <Tip term="Prediction interval" />
                </td>
                <td>
                  {interval.low.toFixed(0)} – {interval.high.toFixed(0)} L/min
                </td>
              </tr>
            )}
            <tr>
              <td>
                Blowdown <Tip term="Blowdown" />
              </td>
              <td>{forecast ? `${forecast.predicted_blowdown.toFixed(1)} L/min` : "—"}</td>
            </tr>
            <tr>
              <td>Training MAE</td>
              <td>{metric?.training_mae != null ? `${metric.training_mae} L/min` : "—"}</td>
            </tr>
            <tr>
              <td>
                Persistence baseline <Tip term="Persistence baseline" />
              </td>
              <td>
                {persistence30 != null ? (
                  <>
                    <span style={{ color: modelWins ? "var(--ok)" : "var(--warn)" }}>
                      {persistence30.toFixed(1)} L/min
                    </span>
                    {modelWins && (
                      <span style={{ color: "var(--ok)", marginLeft: 6, fontSize: 11 }}>
                        ↓ {improvement}% improvement
                      </span>
                    )}
                  </>
                ) : "—"}
              </td>
            </tr>
            <tr>
              <td>Verified samples</td>
              <td>{metric?.samples ?? "—"}</td>
            </tr>
          </tbody>
        </table>

        {/* Feature importance */}
        {topFeatures.length > 0 && (
          <div className="feature-importance">
            <div
              className="feature-importance-title"
              style={{ marginBottom: 12 }}
            >
              Top feature drivers (water demand)
            </div>
            {topFeatures.map((item) => {
              const pct = (item.importance / maxImportance) * 100;
              return (
                <div className="feature-bar-row" key={item.feature}>
                  <span className="feature-bar-name" title={item.feature}>
                    {item.feature}
                  </span>
                  <span className="feature-bar-track">
                    <span
                      className="feature-bar-fill"
                      style={{
                        width: `${pct}%`,
                        background: `linear-gradient(90deg, #38bdf8 ${100 - pct}%, #2dd4bf 100%)`,
                      }}
                    />
                  </span>
                  <span className="feature-bar-value">
                    {item.importance.toFixed(3)}
                  </span>
                </div>
              );
            })}
          </div>
        )}

        {/* Retrain button */}
        <div style={{ marginTop: "auto", paddingTop: 16, borderTop: "1px solid var(--border-soft)" }}>
          <div
            style={{
              fontSize: 11,
              color: "var(--muted)",
              marginBottom: 8,
              lineHeight: 1.5,
            }}
          >
            Retrains on the last 7 days of telemetry. Promoted only if test MAE
            beats the current model by ≥3%.
          </div>
          <RetrainControl onRetrain={retrainModel} />
        </div>
      </div>
    </div>
  );
}