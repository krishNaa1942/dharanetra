import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api";
import type { DharanetraData } from "../useDharanetraData";
import { Tip } from "./Tip";
import { UpdatedAgo } from "./UpdatedAgo";

const COMPONENT_LABELS: Record<string, string> = {
  tds: "TDS",
  orp: "ORP",
  ph: "pH",
  temperature: "Temperature",
  stability: "Scaling balance",
};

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

  return (
    <div className="panel-grid">
      <div className="panel">
        <div className="panel-header">
          <span>
            Water quality assessment <Tip term="Water quality score" />
          </span>
          <UpdatedAgo at={data.updatedAt.quality} />
        </div>
        <div className="score-block">
          <div className="score-value" style={{ color: quality?.band === "SAFE" ? "var(--ok)" : quality?.band === "TREATMENT" ? "var(--warn)" : "var(--danger)" }}>
            {quality ? quality.score.toFixed(0) : "—"}
          </div>
          <div className="score-band">{quality?.band ?? "no data"}</div>
          <div className="score-note">{quality?.note}</div>
        </div>
        <div className="chart-box">
          <ResponsiveContainer width="100%" height={200}>
            <BarChart data={components} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
              <XAxis type="number" domain={[0, 100]} stroke="#64748b" tick={{ fontSize: 11 }} />
              <YAxis type="category" dataKey="name" stroke="#64748b" tick={{ fontSize: 11 }} width={90} />
              <Tooltip
                contentStyle={{ background: "#0f172a", border: "1px solid #334155", borderRadius: 8 }}
                labelStyle={{ color: "#e2e8f0" }}
              />
              <Bar dataKey="value" fill="#38bdf8" radius={[0, 4, 4, 0]} name="score" />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel">
        <div className="panel-header">
          <span>Decision</span>
          <div className="evaluate-control">
            <button
              className="btn-evaluate"
              onClick={() => void handleEvaluate()}
              disabled={evaluating}
            >
              {evaluating ? "evaluating…" : "Run decision engine"}
            </button>
            {evaluateMsg && <span className="evaluate-msg">{evaluateMsg}</span>}
          </div>
        </div>
        {decision ? (
          <>
            <div className={`decision-chip chip-${decision.decision.toLowerCase()}`}>{decision.decision}</div>
            <p className="reason">{decision.reason}</p>
            <table className="kv-table">
              <tbody>
                <tr>
                  <td>Quality band</td>
                  <td>{decision.quality_band}</td>
                </tr>
                <tr>
                  <td>Confidence</td>
                  <td>{(decision.confidence * 100).toFixed(0)}%</td>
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
          <p className="reason">Run the simulator to generate a decision.</p>
        )}
        {sensor && (
          <>
            <div className="panel-header">
              <span>Latest readings</span>
            </div>
            <table className="kv-table">
              <tbody>
                <tr>
                  <td>
                    pH <Tip term="pH" />
                  </td>
                  <td>{sensor.ph.toFixed(2)}</td>
                </tr>
                <tr>
                  <td>
                    TDS <Tip term="TDS" />
                  </td>
                  <td>{sensor.tds.toFixed(0)} ppm</td>
                </tr>
                <tr>
                  <td>
                    ORP <Tip term="ORP" />
                  </td>
                  <td>{sensor.orp.toFixed(0)} mV</td>
                </tr>
                <tr>
                  <td>
                    Conductivity <Tip term="Conductivity" />
                  </td>
                  <td>{sensor.conductivity.toFixed(2)} mS/cm</td>
                </tr>
                <tr>
                  <td>
                    Water temperature <Tip term="pH" />
                  </td>
                  <td>{sensor.temperature.toFixed(1)} °C</td>
                </tr>
              </tbody>
            </table>
          </>
        )}
      </div>
    </div>
  );
}