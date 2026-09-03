import type { DharanetraData } from "../useDharanetraData";
import { KpiCard } from "./KpiCard";
import { UpdatedAgo } from "./UpdatedAgo";

function reductionColor(pct: number): string {
  if (pct >= 60) return "var(--ok)";
  if (pct >= 30) return "var(--warn)";
  return "var(--danger)";
}

function reductionClass(pct: number): string {
  if (pct >= 60) return "cell-good";
  if (pct >= 30) return "cell-warn";
  return "cell-danger";
}

export function ImpactPanel({ data }: { data: DharanetraData }) {
  const { metrics, baseline } = data;
  const rows = baseline?.scenarios ?? [];

  return (
    <div className="panel-grid">
      {/* ── KPI Summary Row ── */}
      <div className="panel panel-wide">
        <div className="panel-header">
          <span>Impact — 24h window</span>
          <UpdatedAgo at={data.updatedAt.metrics} />
        </div>
        <div className="kpi-grid">
          <KpiCard
            label="Freshwater reduction"
            value={metrics ? metrics.freshwater_reduction_pct.toFixed(1) : "—"}
            unit="%"
            tone="green"
            tip="Freshwater reduction"
            icon="💧"
          />
          <KpiCard
            label="Reuse rate"
            value={metrics ? metrics.reuse_rate_pct.toFixed(1) : "—"}
            unit="%"
            tone="green"
            tip="Reuse rate"
            icon="♻"
          />
          <KpiCard
            label="Water reused (24h)"
            value={metrics ? (metrics.reclaimed_volume_l / 1000).toFixed(1) : "—"}
            unit="kL"
            tip="Reclaimed water"
            sub="replacing freshwater intake"
            icon="🔄"
          />
          <KpiCard
            label="Freshwater drawn (24h)"
            value={metrics ? (metrics.freshwater_volume_l / 1000).toFixed(1) : "—"}
            unit="kL"
            tone="blue"
            tip="Freshwater intake"
            icon="🚰"
          />
          <KpiCard
            label="Blowdown recovered"
            value={metrics ? (metrics.recovered_blowdown_l / 1000).toFixed(1) : "—"}
            unit="kL"
            tip="Blowdown"
            sub={`${(metrics?.recovery_assumption ?? 0) * 100}% recovery assumption`}
            icon="⬆"
          />
          <KpiCard
            label="WUE — total water"
            value={
              metrics?.wue_total_l_per_kwh != null
                ? metrics.wue_total_l_per_kwh.toFixed(3)
                : "—"
            }
            unit="L/kWh"
            tip="WUE"
            sub="total water / IT energy"
            icon="⚡"
          />
        </div>
      </div>

      {/* ── Scenario Comparison Table ── */}
      <div className="panel panel-wide">
        <div className="panel-header">
          <span>Scenario comparison — baseline vs Dharanetra</span>
          <span className="panel-sub">
            {baseline
              ? `${baseline.rows.toLocaleString()} dataset steps · simulated`
              : "run ml/evaluation/baseline_comparison.py"}
          </span>
        </div>

        {rows.length === 0 ? (
          <div className="empty-hint">
            No baseline data — run <code>ml/evaluation/baseline_comparison.py</code> to generate.
          </div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Scenario</th>
                  <th>Baseline (kL)</th>
                  <th>Dharanetra (kL)</th>
                  <th>Reclaimed (kL)</th>
                  <th>Freshwater reduction</th>
                  <th>Avg TDS (ppm)</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const reduction = row.freshwater_reduction_pct;
                  return (
                    <tr key={row.scenario}>
                      <td>
                        <span
                          style={{
                            fontFamily: "var(--mono)",
                            fontSize: 12,
                            background: "rgba(100,140,200,0.08)",
                            padding: "2px 8px",
                            borderRadius: 6,
                          }}
                        >
                          {row.scenario}
                        </span>
                      </td>
                      <td>{(row.baseline_freshwater_l / 1000).toFixed(0)}</td>
                      <td style={{ color: "var(--ok)", fontWeight: 600 }}>
                        {(row.dharanetra_freshwater_l / 1000).toFixed(0)}
                      </td>
                      <td>{(row.reclaimed_l / 1000).toFixed(0)}</td>
                      <td>
                        <div className="impact-reduction-cell">
                          <span className={reductionClass(reduction)}>
                            {reduction.toFixed(1)}%
                          </span>
                          <span className="impact-mini-track">
                            <span
                              className="impact-mini-fill"
                              style={{
                                width: `${Math.min(100, reduction)}%`,
                                background: reductionColor(reduction),
                              }}
                            />
                          </span>
                        </div>
                      </td>
                      <td
                        style={{
                          color:
                            row.avg_tds_ppm > 1500
                              ? "var(--warn)"
                              : row.avg_tds_ppm > 2000
                              ? "var(--danger)"
                              : undefined,
                        }}
                      >
                        {row.avg_tds_ppm.toFixed(0)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}