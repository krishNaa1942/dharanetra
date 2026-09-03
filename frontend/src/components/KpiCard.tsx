import { useEffect, useRef } from "react";
import { Sparkline } from "./Sparkline";
import { Tip } from "./Tip";

interface KpiCardProps {
  label: string;
  value: string;
  unit?: string;
  sub?: string;
  tone?: "green" | "amber" | "red" | "blue" | "violet" | "default";
  loading?: boolean;
  tip?: string;
  delta?: { text: string; tone: "green" | "red" | "default" } | null;
  spark?: number[];
  icon?: string;
}

const TONES: Record<string, string> = {
  green:  "var(--ok)",
  amber:  "var(--warn)",
  red:    "var(--danger)",
  blue:   "var(--accent)",
  violet: "var(--violet)",
  default: "var(--text)",
};

function AnimatedValue({ to }: { to: string }) {
  const spanRef = useRef<HTMLSpanElement>(null);
  const prev = useRef<string>(to);

  useEffect(() => {
    const el = spanRef.current;
    if (!el) return;
    const num = parseFloat(to);
    const prevNum = parseFloat(prev.current);
    if (isNaN(num) || isNaN(prevNum) || to === prev.current) {
      prev.current = to;
      return;
    }
    // Brief flash animation on value change
    el.style.opacity = "0.4";
    el.style.transform = "translateY(-4px)";
    const t = requestAnimationFrame(() => {
      el.style.transition = "opacity 300ms, transform 300ms";
      el.style.opacity = "1";
      el.style.transform = "translateY(0)";
    });
    prev.current = to;
    return () => cancelAnimationFrame(t);
  }, [to]);

  return <span ref={spanRef}>{to}</span>;
}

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
  icon,
}: KpiCardProps) {
  const toneClass = tone !== "default" ? `tone-${tone}` : "";
  return (
    <div className={`kpi-card ${toneClass}`}>
      <div className="kpi-label">
        {icon && <span style={{ fontSize: 12 }}>{icon}</span>}
        {label}
        {tip && <Tip term={tip} />}
      </div>

      {loading ? (
        <div className="kpi-shimmer" aria-label="loading" />
      ) : (
        <div className="kpi-value" style={{ color: TONES[tone] }}>
          <AnimatedValue to={value} />
          {unit && <span className="kpi-unit">{unit}</span>}
          {delta && (
            <span className={`kpi-delta delta-${delta.tone}`}>{delta.text}</span>
          )}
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
