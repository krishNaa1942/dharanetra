import {
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { SensorReading } from "../types";

export function QualityTrend({ readings }: { readings: SensorReading[] }) {
  const points = readings
    .map((reading) => ({
      t: new Date(reading.timestamp).toLocaleTimeString([], { hour12: false }),
      tds: reading.tds,
      blowdown: reading.blowdown_rate,
    }))
    .reverse();

  if (points.length === 0) {
    return (
      <p className="empty-hint">
        No sensor history yet. Start the simulator to see the trend:{" "}
        <code>python -m simulator.sensor_simulator --api-url http://127.0.0.1:8000</code>
      </p>
    );
  }

  return (
    <div className="chart-box">
      <ResponsiveContainer width="100%" height={220}>
        <ComposedChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" vertical={false} />
          <XAxis
            dataKey="t"
            stroke="#64748b"
            tick={{ fontSize: 10 }}
            minTickGap={48}
            interval="preserveStartEnd"
          />
          <YAxis
            yAxisId="tds"
            stroke="#64748b"
            tick={{ fontSize: 10 }}
            unit=" ppm"
            width={68}
            domain={["auto", "auto"]}
          />
          <YAxis
            yAxisId="bd"
            orientation="right"
            stroke="#64748b"
            tick={{ fontSize: 10 }}
            unit=" L/min"
            width={62}
          />
          <Tooltip
            contentStyle={{ background: "#0f172a", border: "1px solid #334155", borderRadius: 8 }}
            labelStyle={{ color: "#e2e8f0" }}
            itemStyle={{ color: "#e2e8f0" }}
          />
          <Line yAxisId="tds" dataKey="tds" name="TDS" stroke="#a78bfa" strokeWidth={2} dot={false} />
          <Line yAxisId="bd" dataKey="blowdown" name="Blowdown" stroke="#22d3ee" strokeWidth={2} dot={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}