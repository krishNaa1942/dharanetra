import { useEffect, useRef } from "react";

interface GaugeArcProps {
  value: number;       // 0–100
  max?: number;        // defaults 100
  size?: number;       // svg px
  stroke?: number;     // track thickness
  color?: string;
  label?: string;      // band label below value
  note?: string;       // small note below label
}

const COLOR_BY_VALUE = (v: number) => {
  if (v >= 85) return "var(--ok)";
  if (v >= 65) return "var(--warn)";
  if (v >= 40) return "#fb923c"; // orange
  return "var(--danger)";
};

export function GaugeArc({
  value,
  max = 100,
  size = 200,
  stroke = 14,
  color,
  label,
  note,
}: GaugeArcProps) {
  const fillRef = useRef<SVGCircleElement>(null);

  const cx = size / 2;
  const cy = size / 2;
  const r = (size - stroke * 2) / 2 - 4;

  // Arc goes from -215deg to +35deg (250deg sweep) starting bottom-left
  const startAngle = -215;
  const totalSweep = 250;
  const circumference = 2 * Math.PI * r;
  const arcLength = (totalSweep / 360) * circumference;

  const pct = Math.min(1, Math.max(0, value / max));
  const filled = pct * arcLength;
  const gap = arcLength - filled;

  const resolvedColor = color ?? COLOR_BY_VALUE(value);

  // Animate stroke-dashoffset on mount/value change
  useEffect(() => {
    const el = fillRef.current;
    if (!el) return;
    // Set initial (empty) then transition to filled
    el.style.strokeDashoffset = String(arcLength);
    const raf = requestAnimationFrame(() => {
      el.style.transition = "stroke-dashoffset 1.1s cubic-bezier(0.4, 0, 0.2, 1)";
      el.style.strokeDashoffset = String(arcLength - filled);
    });
    return () => cancelAnimationFrame(raf);
  }, [value, arcLength, filled]);

  // Convert angle to x,y on circle
  function polar(deg: number) {
    const rad = ((deg - 90) * Math.PI) / 180;
    return { x: cx + r * Math.cos(rad), y: cy + r * Math.sin(rad) };
  }

  // Build the arc path string for the track
  function arcPath(angleDeg: number) {
    const start = polar(startAngle);
    const end = polar(startAngle + angleDeg);
    const large = angleDeg > 180 ? 1 : 0;
    return `M ${start.x} ${start.y} A ${r} ${r} 0 ${large} 1 ${end.x} ${end.y}`;
  }

  return (
    <div className="gauge-wrap">
      <svg
        className="gauge-svg"
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        aria-label={`Score ${value} out of ${max}`}
        role="img"
      >
        {/* Glow filter */}
        <defs>
          <filter id="gauge-glow" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="3" result="blur" />
            <feMerge>
              <feMergeNode in="blur" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* Track */}
        <path
          d={arcPath(totalSweep)}
          fill="none"
          stroke="rgba(100, 140, 200, 0.1)"
          strokeWidth={stroke}
          strokeLinecap="round"
        />

        {/* Filled arc — uses stroke-dasharray trick via circle, same approach */}
        <path
          d={arcPath(totalSweep)}
          fill="none"
          stroke={resolvedColor}
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${filled} ${gap + 0.01}`}
          style={{
            filter: `drop-shadow(0 0 6px ${resolvedColor})`,
            transition: "stroke-dasharray 1.1s cubic-bezier(0.4,0,0.2,1), stroke 400ms",
          }}
        />

        {/* Centre value */}
        <text
          x={cx}
          y={cy - (label ? 10 : 0)}
          className="gauge-value-text"
          fontSize={size * 0.2}
          fill={resolvedColor}
        >
          {Math.round(value)}
        </text>

        {/* Band label */}
        {label && (
          <text
            x={cx}
            y={cy + size * 0.14}
            className="gauge-label-text"
            fontSize={10}
            fill="var(--text)"
            letterSpacing="2"
          >
            {label}
          </text>
        )}
      </svg>

      {/* Note below SVG */}
      {note && (
        <p
          style={{
            color: "var(--muted)",
            fontSize: 11,
            textAlign: "center",
            maxWidth: size,
            margin: "4px auto 0",
            lineHeight: 1.5,
          }}
        >
          {note}
        </p>
      )}
    </div>
  );
}
