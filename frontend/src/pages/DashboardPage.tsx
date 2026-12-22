import { useEffect, useState } from "react";
import { ArrowUpRight, CheckCircle2, FileText, Landmark } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { dashboardApi } from "../api/dashboardApi";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { StatusBadge } from "../components/common/StatusBadge";
import { AgingBucketsCard } from "../components/dashboard/AgingBucketsCard";
import { DailyBriefingCard } from "../components/dashboard/DailyBriefingCard";
import { ExceptionBreakdownChart } from "../components/dashboard/ExceptionBreakdownChart";
import { KpiCard } from "../components/dashboard/KpiCard";
import { RealDataSyncCard } from "../components/dashboard/RealDataSyncCard";
import { RiskModelCard } from "../components/dashboard/RiskModelCard";
import { RecentActivityFeed } from "../components/dashboard/RecentActivityFeed";
import { ReconciliationChart } from "../components/dashboard/ReconciliationChart";
import { AuditLogItem, DashboardAging, DashboardCharts, DashboardSummary } from "../types/dashboard";

function fmtMoney(val: number): string {
  return `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function DashboardPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const navigate = useNavigate();
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [charts, setCharts] = useState<DashboardCharts | null>(null);
  const [aging, setAging] = useState<DashboardAging | null>(null);
  const [activity, setActivity] = useState<AuditLogItem[]>([]);
  const [localRefresh, setLocalRefresh] = useState(0);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    Promise.all([
      dashboardApi.summary(),
      dashboardApi.charts(),
      dashboardApi.aging(),
      dashboardApi.recentActivity(6),
    ])
      .then(([s, c, ag, a]) => {
        setSummary(s);
        setCharts(c);
        setAging(ag);
        setActivity(a);
      })
      .catch(setError);
  }, [refreshKey, localRefresh]);

  if (error) {
    return <ErrorBanner error={error} onDismiss={() => setError(null)} />;
  }

  if (!summary || !charts) {
    return <div style={{ color: "var(--text-muted)" }}>Loading dashboard metrics...</div>;
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      {/* Top 4 KPI Cards */}
      <div className="grid-4">
        <KpiCard
          title="Total Invoiced"
          value={fmtMoney(summary.total_invoiced_amount)}
          subtitle={`${summary.total_invoices} invoices · ${summary.total_payments} payments`}
          icon={<FileText size={16} />}
        />

        <KpiCard
          title="Auto-Match Rate"
          value={`${summary.match_rate_percent.toFixed(1)}%`}
          progressPercent={summary.match_rate_percent}
          subtitle={`${summary.matched_invoices} of ${summary.total_invoices} invoices matched`}
          icon={<CheckCircle2 size={16} color="var(--emerald)" />}
        />

        <KpiCard
          title="Open Exposure"
          value={fmtMoney(summary.open_exposure_amount)}
          subtitle="Unpaid & flagged invoices"
          icon={<Landmark size={16} />}
        />

        <KpiCard
          title="Active Exceptions"
          value={summary.active_exceptions_count}
          icon={<ArrowUpRight size={16} color="var(--rose)" />}
          onClick={() => navigate("/exceptions")}
          footer={
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              <span className="badge badge-high">{summary.high_severity_exceptions} High</span>
              <span className="badge badge-medium">{summary.medium_severity_exceptions} Med</span>
              <span className="badge badge-low">{summary.low_severity_exceptions} Low</span>
            </div>
          }
        />
      </div>

      <DailyBriefingCard
        refreshKey={refreshKey + localRefresh}
        onRefresh={() => setLocalRefresh((n) => n + 1)}
      />

      {/* Middle Charts Row */}
      <div className="grid-2">
        <ReconciliationChart
          items={charts.invoice_status_breakdown}
          totalInvoices={summary.total_invoices}
          totalAmount={summary.total_invoiced_amount}
        />
        <ExceptionBreakdownChart items={charts.exception_category_breakdown} />
      </div>

      {/* Live Unpaid Aging Buckets (CR-24) */}
      {aging && <AgingBucketsCard aging={aging} />}

      {/* Live External Real-Data Feed & Daily Auto-Sync */}
      <RealDataSyncCard onSynced={() => setLocalRefresh((n) => n + 1)} />

      <RiskModelCard />

      {/* Bottom Row: Top Vendors + Last Run / Activity */}
      <div className="grid-dashboard-bottom">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Top Vendors by Volume</h3>
              <p className="card-subtitle">Exposure and automated match rate per counterparty</p>
            </div>
            <Link to="/vendors" className="link-btn">
              All Vendors
            </Link>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Vendor</th>
                  <th className="text-right">Invoices</th>
                  <th className="text-right">Total Volume</th>
                  <th>Match Rate</th>
                </tr>
              </thead>
              <tbody>
                {charts.top_vendors.map((v) => {
                  const tone =
                    v.match_rate_percent >= 75 ? "" : v.match_rate_percent >= 50 ? "amber" : "rose";
                  return (
                    <tr key={v.vendor}>
                      <td style={{ fontWeight: 600 }}>{v.vendor}</td>
                      <td className="text-right mono">{v.invoice_count}</td>
                      <td className="text-right mono">{fmtMoney(v.total_amount)}</td>
                      <td>
                        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                          <div className="progress-track" style={{ maxWidth: 86 }}>
                            <div
                              className={`progress-fill ${tone}`}
                              style={{ width: `${v.match_rate_percent}%` }}
                            />
                          </div>
                          <span className="mono" style={{ fontSize: 12 }}>
                            {v.match_rate_percent.toFixed(1)}%
                          </span>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div className="card">
            <div className="card-header">
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <h3 className="card-title">Last Reconciliation Run</h3>
                {summary.last_run && (
                  <span className="badge badge-slate mono">#{summary.last_run.run_id}</span>
                )}
              </div>
              {summary.last_run && <StatusBadge value={summary.last_run.status} />}
            </div>

            {summary.last_run ? (
              <div>
                <div style={{ display: "grid", gridTemplateColumns: "repeat(3, 1fr)", gap: 10 }}>
                  <div
                    style={{
                      padding: 12,
                      borderRadius: 8,
                      background: "var(--bg-canvas)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Matched</div>
                    <div className="mono" style={{ fontWeight: 700, fontSize: 15, marginTop: 2 }}>
                      {summary.last_run.matched_count} inv
                    </div>
                  </div>
                  <div
                    style={{
                      padding: 12,
                      borderRadius: 8,
                      background: "var(--bg-canvas)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Exceptions</div>
                    <div className="mono" style={{ fontWeight: 700, fontSize: 15, marginTop: 2 }}>
                      {summary.last_run.exception_count} active
                    </div>
                  </div>
                  <div
                    style={{
                      padding: 12,
                      borderRadius: 8,
                      background: "var(--bg-canvas)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Payments</div>
                    <div className="mono" style={{ fontWeight: 700, fontSize: 15, marginTop: 2 }}>
                      {summary.last_run.total_payments} rows
                    </div>
                  </div>
                </div>
                <div style={{ marginTop: 12, fontSize: 12, color: "var(--text-muted)" }}>
                  Executed {new Date(summary.last_run.started_at).toLocaleString()}
                </div>
              </div>
            ) : (
              <div style={{ color: "var(--text-muted)", fontSize: 13 }}>
                No reconciliation run executed yet. Click <strong>Run Reconciliation</strong> above.
              </div>
            )}
          </div>

          <RecentActivityFeed items={activity} />
        </div>
      </div>
    </div>
  );
}
