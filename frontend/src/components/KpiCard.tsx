import { Sparkline } from "./Sparkline";
import { Tip } from "./Tip";

interface KpiCardProps {
  label: string;
  value: string;
  unit?: string;
  sub?: string;
  tone?: "green" | "amber" | "red" | "blue" | "default";
  loading?: boolean;
  tip?: string;
  delta?: { text: string; tone: "green" | "red" | "default" } | null;
  spark?: number[];
}

const TONES: Record<string, string> = {
  green: "var(--ok)",
  amber: "var(--warn)",
  red: "var(--danger)",
  blue: "var(--accent)",
  default: "var(--text)",
};

export function KpiCard({
  label,
  value,
  unit,
  sub,
  tone = "default",
  loading,
  tip,
  delta,
  spark,
}: KpiCardProps) {
  return (
    <div className="kpi-card">
      <div className="kpi-label">
        {label}
        {tip && <Tip term={tip} />}
      </div>
      {loading ? (
        <div className="kpi-shimmer" aria-label="loading" />
      ) : (
        <div className="kpi-value" style={{ color: TONES[tone] }}>
          {value}
          {unit && <span className="kpi-unit">{unit}</span>}
          {delta && <span className={`kpi-delta delta-${delta.tone}`}>{delta.text}</span>}
        </div>
      )}
      {sub && <div className="kpi-sub">{sub}</div>}
      {spark && spark.length >= 2 && (
        <div className="kpi-spark">
          <Sparkline points={spark} tone={TONES[tone]} />
        </div>
      )}
    </div>
  );
}
