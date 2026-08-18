import type { DharanetraData } from "../useDharanetraData";
import { KpiCard } from "./KpiCard";
import { UpdatedAgo } from "./UpdatedAgo";

export function ImpactPanel({ data }: { data: DharanetraData }) {
  const { metrics, baseline } = data;
  const rows = baseline?.scenarios ?? [];

  return (
    <div className="panel-grid">
      <div className="panel panel-wide">
        <div className="panel-header">
          <span>Impact — 24h window (measured from live telemetry)</span>
          <UpdatedAgo at={data.updatedAt.metrics} />
        </div>
        <div className="kpi-grid">
          <KpiCard
            label="Freshwater reduction"
            value={metrics ? metrics.freshwater_reduction_pct.toFixed(1) : "—"}
            unit="%"
            tone="green"
            tip="Freshwater reduction"
          />
          <KpiCard
            label="Reuse rate"
            value={metrics ? metrics.reuse_rate_pct.toFixed(1) : "—"}
            unit="%"
            tone="green"
            tip="Reuse rate"
          />
          <KpiCard
            label="Water reused (24h)"
            value={metrics ? (metrics.reclaimed_volume_l / 1000).toFixed(1) : "—"}
            unit="kL"
            tip="Reclaimed water"
            sub="replacing freshwater intake"
          />
          <KpiCard
            label="Freshwater drawn (24h)"
            value={metrics ? (metrics.freshwater_volume_l / 1000).toFixed(1) : "—"}
            unit="kL"
            tone="blue"
            tip="Freshwater intake"
          />
          <KpiCard
            label="Blowdown recovered"
            value={metrics ? (metrics.recovered_blowdown_l / 1000).toFixed(1) : "—"}
            unit="kL"
            tip="Blowdown"
            sub={`${(metrics?.recovery_assumption ?? 0) * 100}% recovery assumption (prototype)`}
          />
          <KpiCard
            label="WUE — total water"
            value={metrics?.wue_total_l_per_kwh != null ? metrics.wue_total_l_per_kwh.toFixed(3) : "—"}
            unit="L/kWh"
            tip="WUE"
            sub="annual site water / IT energy (prototype window)"
          />
        </div>
      </div>

      <div className="panel panel-wide">
        <div className="panel-header">
          <span>Scenario comparison — baseline vs Dharanetra (simulated dataset)</span>
          <span className="panel-sub">
            {baseline ? `${baseline.rows.toLocaleString()} steps` : "run ml/evaluation/baseline_comparison.py"}
          </span>
        </div>
        <table className="data-table">
          <thead>
            <tr>
              <th>Scenario</th>
              <th>Baseline freshwater (kL)</th>
              <th>Dharanetra freshwater (kL)</th>
              <th>Reclaimed (kL)</th>
              <th>Freshwater reduction</th>
              <th>Avg TDS (ppm)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.scenario}>
                <td>{row.scenario}</td>
                <td>{(row.baseline_freshwater_l / 1000).toFixed(0)}</td>
                <td>{(row.dharanetra_freshwater_l / 1000).toFixed(0)}</td>
                <td>{(row.reclaimed_l / 1000).toFixed(0)}</td>
                <td>{row.freshwater_reduction_pct.toFixed(1)}%</td>
                <td>{row.avg_tds_ppm.toFixed(0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}