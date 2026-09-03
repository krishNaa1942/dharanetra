import { useState } from "react";
import { api } from "../api";
import type { DharanetraData } from "../useDharanetraData";
import { GaugeArc } from "./GaugeArc";
import { Tip } from "./Tip";
import { UpdatedAgo } from "./UpdatedAgo";

const COMPONENT_LABELS: Record<string, string> = {
  tds:         "TDS",
  orp:         "ORP",
  ph:          "pH",
  temperature: "Temperature",
  stability:   "Scaling balance",
};

function scoreColor(v: number): string {
  if (v >= 75) return "#34d399";
  if (v >= 50) return "#fbbf24";
  return "#f87171";
}

function scoreClass(v: number): string {
  if (v >= 75) return "score-high";
  if (v >= 50) return "score-mid";
  return "score-low";
}

export function QualityPanel({ data }: { data: DharanetraData }) {
  const { quality, decision, sensor } = data;
  const [evaluating, setEvaluating] = useState(false);
  const [evaluateMsg, setEvaluateMsg] = useState<string | null>(null);

  const components = quality
    ? Object.entries(quality.components).map(([key, value]) => ({
        name: COMPONENT_LABELS[key] ?? key,
        value: Math.round(value * 100),
      }))
    : [];

  async function handleEvaluate() {
    if (evaluating) return;
    setEvaluating(true);
    setEvaluateMsg(null);
    try {
      const response = await api.evaluateDecision();
      if (response) {
        setEvaluateMsg("decision logged to the ledger");
        data.refresh();
      } else {
        setEvaluateMsg("evaluation failed — no telemetry?");
      }
    } catch {
      setEvaluateMsg("evaluation failed — API unreachable");
    } finally {
      setEvaluating(false);
      window.setTimeout(() => setEvaluateMsg(null), 6_000);
    }
  }

  const decisionKey = decision?.decision?.toLowerCase() ?? "default";

  return (
    <div className="panel-grid">
      {/* ── Quality Score Panel ── */}
      <div className="panel">
        <div className="panel-header">
          <span>
            Water quality assessment <Tip term="Water quality score" />
          </span>
          <UpdatedAgo at={data.updatedAt.quality} />
        </div>

        {/* Animated gauge arc */}
        <GaugeArc
          value={quality?.score ?? 0}
          label={quality?.band}
          note={quality?.note}
          size={200}
          stroke={14}
        />

        {/* Component scores as custom bars */}
        {components.length > 0 && (
          <div style={{ marginTop: 20 }}>
            <div className="feature-importance-title" style={{ marginBottom: 10 }}>
              Component breakdown
            </div>
            {components.map((c) => (
              <div key={c.name} className="comp-bar-row">
                <span className="comp-bar-name">{c.name}</span>
                <span className="comp-bar-track">
                  <span
                    className={`comp-bar-fill ${scoreClass(c.value)}`}
                    style={{ width: `${c.value}%` }}
                  />
                </span>
                <span className="comp-bar-value" style={{ color: scoreColor(c.value) }}>
                  {c.value}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* ── Decision Panel ── */}
      <div className="panel">
        <div className="panel-header">
          <span>AI Decision Engine</span>
          <div className="evaluate-control">
            <button
              className="btn-evaluate"
              onClick={() => void handleEvaluate()}
              disabled={evaluating}
            >
              {evaluating ? "evaluating…" : "▶ Run engine"}
            </button>
            {evaluateMsg && <span className="evaluate-msg">✓ {evaluateMsg}</span>}
          </div>
        </div>

        {decision ? (
          <>
            <div className={`decision-chip chip-${decisionKey}`}>
              <span style={{ fontSize: 16 }}>
                {decisionKey === "reuse" ? "♻" : decisionKey === "ro" ? "⚗" : "⛔"}
              </span>
              {decision.decision}
            </div>
            <p className="reason">{decision.reason}</p>

            <table className="kv-table">
              <tbody>
                <tr>
                  <td>Quality band</td>
                  <td>{decision.quality_band}</td>
                </tr>
                <tr>
                  <td>Confidence</td>
                  <td style={{ color: decision.confidence >= 0.85 ? "var(--ok)" : "var(--warn)" }}>
                    {(decision.confidence * 100).toFixed(0)}%
                  </td>
                </tr>
                <tr>
                  <td>Logged event</td>
                  <td>{decision.event.type}</td>
                </tr>
                <tr>
                  <td>Cooling load</td>
                  <td>{decision.context.cooling_load.toFixed(0)}%</td>
                </tr>
                <tr>
                  <td>STP supply</td>
                  <td>{decision.context.stp_share.toFixed(0)}%</td>
                </tr>
              </tbody>
            </table>
          </>
        ) : (
          <p className="reason" style={{ paddingTop: 8 }}>
            Run the simulator to generate a decision.
          </p>
        )}

        {/* Latest sensor readings */}
        {sensor && (
          <>
            <div
              className="panel-header"
              style={{ marginTop: 20, marginBottom: 10 }}
            >
              <span>Latest readings</span>
            </div>
            <table className="kv-table">
              <tbody>
                {[
                  { label: "pH", term: "pH", val: sensor.ph.toFixed(2), warn: sensor.ph < 6.5 || sensor.ph > 8.5 },
                  { label: "TDS", term: "TDS", val: `${sensor.tds.toFixed(0)} ppm`, warn: sensor.tds > 1500 },
                  { label: "ORP", term: "ORP", val: `${sensor.orp.toFixed(0)} mV`, warn: sensor.orp < 200 },
                  { label: "Conductivity", term: "Conductivity", val: `${sensor.conductivity.toFixed(2)} mS/cm`, warn: false },
                  { label: "Water temp", term: "pH", val: `${sensor.temperature.toFixed(1)} °C`, warn: sensor.temperature > 45 },
                ].map(({ label, term, val, warn }) => (
                  <tr key={label}>
                    <td>
                      {label} <Tip term={term} />
                    </td>
                    <td style={{ color: warn ? "var(--warn)" : undefined }}>{val}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>
    </div>
  );
}