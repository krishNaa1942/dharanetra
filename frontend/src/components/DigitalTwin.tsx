import type { DharanetraData } from "../useDharanetraData";
import { UpdatedAgo } from "./UpdatedAgo";
import { Tip } from "./Tip";
import { GLOSSARY } from "../glossary";

function decisionBox(decision: string | undefined): { label: string; tone: string } {
  if (decision === "REUSE") return { label: "REUSE", tone: "#2dd4bf" };
  if (decision === "RO") return { label: "RO TREATMENT", tone: "#fbbf24" };
  if (decision === "BLOCK") return { label: "BLOCK / ZLD", tone: "#f87171" };
  return { label: "PENDING", tone: "#94a3b8" };
}

function tdsTone(status: string | undefined): string {
  if (status === "RISING") return "#f87171";
  if (status === "FALLING") return "#fbbf24";
  if (status === "IN_BALANCE") return "#2dd4bf";
  return "#64748b";
}

const W = 1040;
const H = 250;

function station(
  cx: number,
  title: string,
  value: string,
  sub: string,
  tone: string,
): JSX.Element {
  return (
    <g>
      <rect x={cx - 60} y={88} width={120} height={72} rx={8} fill="#0f172a" stroke={tone} strokeWidth={1.5} />
      <text x={cx} y={104} textAnchor="middle" className="twin-title">
        {title}
      </text>
      <text x={cx} y={124} textAnchor="middle" className="twin-value">
        {value}
      </text>
      <text x={cx} y={140} textAnchor="middle" className="twin-label">
        {sub}
      </text>
    </g>
  );
}

function levelBar(cx: number, pct: number | null, color: string): JSX.Element {
  const width = 84;
  const fill = pct === null ? 0 : Math.max(0, Math.min(100, pct)) * (width / 100);
  return (
    <g>
      <rect x={cx - 42} y={147} width={width} height={6} rx={3} fill="#1e293b" />
      <rect x={cx - 42} y={147} width={fill} height={6} rx={3} fill={color} className="twin-flow" />
    </g>
  );
}

function chip(label: string, value: string | undefined, tone = "#94a3b8", title?: string): JSX.Element {
  return (
    <span className="twin-chip" title={title}>
      <span style={{ color: tone }}>{value ?? "—"}</span>
      <span>{label}</span>
    </span>
  );
}

export function DigitalTwin({ data }: { data: DharanetraData }) {
  const { operations, decision, twin } = data;
  const stpSupply = operations
    ? Math.round(operations.water_demand * (operations.stp_water_available / 100))
    : 0;
  const box = decisionBox(decision?.decision);
  const tds = twin?.tds;
  const flows = twin?.flows;
  const tanks = twin?.tanks;
  const balance = twin?.water_balance;
  const tTone = tdsTone(tds?.status);
  const balanceTone =
    balance?.status === "SHORTFALL" ? "#f87171" : balance?.status === "SURPLUS" ? "#2dd4bf" : "#94a3b8";
  const makeupFlow = (flows?.makeup_lpm ?? 0) > 0.5 ? flows!.makeup_lpm : 0;
  const trajectory60 = tds?.trajectory?.["60"];

  return (
    <div className="panel">
      <div className="panel-header">
        <span>
          Digital Twin — cooling loop model <Tip term="Digital twin" />
        </span>
        <UpdatedAgo at={data.updatedAt.twin} />
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="twin">
        <defs>
          <marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
            <path d="M0,0 L8,4 L0,8 z" fill="#64748b" />
          </marker>
        </defs>

        {station(68, "STP SUPPLY", `${flows?.reclaimed_lpm ?? stpSupply} L/min`, "reclaimed water", "#38bdf8")}

        <line x1={128} y1={124} x2={176} y2={124} stroke="#38bdf8" strokeWidth={2} className="twin-flow" markerEnd="url(#arrow)" />
        <text x={152} y={111} textAnchor="middle" className="twin-label">
          reclaimed
        </text>

        {station(236, "RECLAIM BUFFER", `${tanks?.reclaimed_buffer_pct ?? "—"}%`, "of demand covered", "#2dd4bf")}
        {levelBar(236, tanks?.reclaimed_buffer_pct ?? null, "#2dd4bf")}

        <line x1={296} y1={124} x2={344} y2={124} stroke="#2dd4bf" strokeWidth={2} className="twin-flow" markerEnd="url(#arrow)" />
        <text x={320} y={111} textAnchor="middle" className="twin-label">
          supply
        </text>

        {station(
          404,
          "COOLING TOWER",
          operations ? `${operations.cooling_load.toFixed(0)}% load` : "—",
          `demand ${operations ? operations.water_demand.toFixed(0) : "—"} L/min`,
          "#94a3b8",
        )}
        {makeupFlow > 0 && (
          <g>
            <line x1={404} y1={84} x2={404} y2={70} stroke="#fbbf24" strokeWidth={2} className="twin-flow" markerEnd="url(#arrow)" />
            <text x={414} y={67} textAnchor="start" className="twin-label" fill="#fbbf24">
              makeup {makeupFlow.toFixed(0)}
            </text>
          </g>
        )}

        <line x1={464} y1={124} x2={512} y2={124} stroke="#fbbf24" strokeWidth={2} className="twin-flow" markerEnd="url(#arrow)" />
        <text x={488} y={111} textAnchor="middle" className="twin-label">
          blowdown
        </text>

        {station(
          572,
          "BLOWDOWN / ZLD",
          flows ? `${flows.blowdown_lpm.toFixed(0)} L/min` : "—",
          "to zero-liquid discharge",
          "#fbbf24",
        )}
        {levelBar(572, tanks?.blowdown_utilization_pct ?? null, "#fbbf24")}

        <line x1={632} y1={124} x2={680} y2={124} stroke="#fbbf24" strokeWidth={2} className="twin-flow" markerEnd="url(#arrow)" />
        <text x={656} y={111} textAnchor="middle" className="twin-label">
          quality
        </text>

        {station(
          740,
          "WATER CHECK",
          tds?.measured_latest != null ? `${tds.measured_latest.toFixed(0)} ppm` : "—",
          `eq ${tds?.equilibrium ?? "—"} · +60′ ${trajectory60 ?? "—"}`,
          tTone,
        )}
        {tds && (
          <text x={740} y={154} textAnchor="middle" className="twin-label" fill={tTone}>
            {tds.status === "RISING" ? "▲ scaling risk" : tds.status === "FALLING" ? "▼ under-cycled" : "● balanced"}
            {tds.slope_ppm_per_min != null ? ` · ${tds.slope_ppm_per_min >= 0 ? "+" : ""}${tds.slope_ppm_per_min.toFixed(2)} ppm/min` : ""}
          </text>
        )}

        <line x1={800} y1={124} x2={848} y2={124} stroke={box.tone} strokeWidth={2} className="twin-flow" markerEnd="url(#arrow)" />
        <text x={824} y={111} textAnchor="middle" className="twin-label">
          decision
        </text>

        {station(908, "AUTOPILOT", box.label, `${decision ? `${(decision.confidence * 100).toFixed(0)}% confidence` : "—"}`, box.tone)}

        <g opacity={0.9}>
          <line x1={908} y1={160} x2={908} y2={196} stroke={box.tone} strokeWidth={2} className="twin-flow" markerEnd="url(#arrow)" />
          <text x={908} y={212} textAnchor="middle" className="twin-label">
            {box.label === "REUSE" ? "logged to ledger · recovered" : "escalate treatment"}
          </text>
        </g>
      </svg>

      <div className="twin-readouts">
        {chip("cycles", twin?.cycles?.toFixed(2), "#94a3b8", GLOSSARY["Cycles of concentration"])}
        {chip("evap L/min", flows?.evaporation_lpm?.toFixed(1), "#94a3b8", GLOSSARY["Evaporation"])}
        {chip("drift L/min", flows?.drift_lpm?.toFixed(2), "#94a3b8", GLOSSARY["Drift"])}
        {chip("makeup L/min", flows?.makeup_lpm?.toFixed(0), "#94a3b8", GLOSSARY["Makeup"])}
        {chip("ZLD util", tanks?.blowdown_utilization_pct != null ? `${tanks.blowdown_utilization_pct.toFixed(0)}%` : undefined, "#fbbf24", GLOSSARY["ZLD"])}
        {chip("TDS τ min", tds?.tau_minutes?.toFixed(0), "#94a3b8", GLOSSARY["TDS τ"])}
        {chip("TDS eq ppm", tds?.equilibrium?.toFixed(0), tTone, GLOSSARY["TDS equilibrium"])}
        {chip("TDS slope", tds?.slope_ppm_per_min != null ? `${tds.slope_ppm_per_min >= 0 ? "+" : ""}${tds.slope_ppm_per_min.toFixed(2)}` : undefined, tTone, GLOSSARY["TDS τ"])}
        {chip(
          "balance",
          balance
            ? balance.status === "SHORTFALL"
              ? `shortfall ${balance.uncovered_lpm.toFixed(0)} L/min`
              : balance.status === "SURPLUS"
                ? "freshwater surplus"
                : "freshwater OK"
            : undefined,
          balanceTone,
          "Is there enough water to cover the tower's demand?",
        )}
        {chip(
          "model",
          twin ? twin.model.name : undefined,
          twin?.status === "OK" ? "#2dd4bf" : twin?.status === "DEGRADED" ? "#fbbf24" : "#64748b",
          "The twin model that derives these numbers (parameters shown in the API response).",
        )}
      </div>
    </div>
  );
}