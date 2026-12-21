import { useCallback, useEffect, useState } from "react";
import { ArrowLeftRight, Link2, Play } from "lucide-react";
import { reconciliationApi } from "../api/reconciliationApi";
import { Column, DataTable } from "../components/common/DataTable";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { StatusBadge } from "../components/common/StatusBadge";
import { ManualMatchModal } from "../components/reconciliation/ManualMatchModal";
import { useAuth } from "../context/AuthContext";
import { MatchType, ReconcileRun, ReconciliationMatch } from "../types/reconciliation";

export function ReconciliationPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const { hasRole } = useAuth();
  const canEdit = hasRole("clerk");

  const [tolerance, setTolerance] = useState("0.50");
  const [matchFilter, setMatchFilter] = useState<MatchType | "">("");
  const [runs, setRuns] = useState<ReconcileRun[]>([]);
  const [matches, setMatches] = useState<ReconciliationMatch[]>([]);
  const [running, setRunning] = useState(false);
  const [showManual, setShowManual] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    Promise.all([
      reconciliationApi.listRuns(),
      reconciliationApi.listMatches(matchFilter),
    ])
      .then(([r, m]) => {
        setRuns(r);
        setMatches(m);
        setError(null);
      })
      .catch(setError);
  }, [matchFilter]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const handleRun = async () => {
    setError(null);
    setRunning(true);
    try {
      await reconciliationApi.run(Number(tolerance) || 0.5);
      load();
    } catch (err) {
      setError(err);
    } finally {
      setRunning(false);
    }
  };

  const matchColumns: Column<ReconciliationMatch>[] = [
    {
      key: "invoice",
      header: "Invoice",
      render: (r) => (
        <div>
          <div className="mono" style={{ fontWeight: 600 }}>
            {r.invoice_id}
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{r.vendor}</div>
        </div>
      ),
    },
    {
      key: "arrow",
      header: "",
      render: () => <ArrowLeftRight size={14} color="var(--text-muted)" />,
    },
    {
      key: "payment",
      header: "Bank Payment",
      render: (r) => (
        <div>
          <div className="mono" style={{ fontWeight: 600 }}>
            {r.payment_id}
          </div>
          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>{r.payer_name}</div>
        </div>
      ),
    },
    {
      key: "amounts",
      header: "Invoiced / Paid",
      align: "right",
      render: (r) => (
        <div className="mono">
          <span>${r.invoice_amount.toFixed(2)}</span>{" "}
          <span style={{ color: "var(--text-muted)" }}>/ ${r.amount_paid.toFixed(2)}</span>
        </div>
      ),
    },
    {
      key: "match_type",
      header: "Match Type",
      render: (r) => <StatusBadge value={r.match_type} />,
    },
    {
      key: "confidence",
      header: "Confidence",
      align: "right",
      render: (r) => <span className="mono">{Math.round(r.confidence * 100)}%</span>,
    },
  ];

  const runColumns: Column<ReconcileRun>[] = [
    {
      key: "run_id",
      header: "Run",
      render: (r) => <span className="mono" style={{ fontWeight: 600 }}>#{r.run_id}</span>,
    },
    { key: "status", header: "Status", render: (r) => <StatusBadge value={r.status} /> },
    {
      key: "matched_count",
      header: "Matched Invoices",
      align: "right",
      render: (r) => <span className="mono">{r.matched_count}</span>,
    },
    {
      key: "exception_count",
      header: "Active Exceptions",
      align: "right",
      render: (r) => <span className="mono">{r.exception_count}</span>,
    },
    {
      key: "started_at",
      header: "Executed At",
      render: (r) => new Date(r.started_at).toLocaleString(),
    },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      {canEdit ? (
        <div className="card">
          <div className="toolbar" style={{ marginBottom: 0 }}>
            <div>
              <h3 className="card-title">Execute 6-Rule Reconciliation</h3>
              <p className="card-subtitle">
                Idempotently pairs invoices and bank payments while preserving manual decisions
              </p>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <label style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
                Tolerance ($)
              </label>
              <input
                className="input mono"
                type="number"
                step="0.01"
                min="0"
                style={{ width: 92 }}
                value={tolerance}
                onChange={(e) => setTolerance(e.target.value)}
              />
              <button className="btn btn-outline" onClick={() => setShowManual(true)}>
                <Link2 size={14} />
                Manual Match
              </button>
              <button className="btn btn-primary" disabled={running} onClick={handleRun}>
                <Play size={14} />
                {running ? "Running..." : "Run Now"}
              </button>
            </div>
          </div>
        </div>
      ) : (
        <div className="banner info">
          <span>Read-only view: only clerks or admins can run reconciliation or create manual matches.</span>
        </div>
      )}

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">Matched Invoice ↔ Payment Pairs</h3>
            <p className="card-subtitle">{matches.length} linked pairs</p>
          </div>
          <div className="filter-pills">
            {(["", "exact", "normalised", "manual"] as const).map((t) => (
              <button
                key={t || "all"}
                className={`pill-tab ${matchFilter === t ? "active" : ""}`}
                onClick={() => setMatchFilter(t)}
              >
                {t || "All"}
              </button>
            ))}
          </div>
        </div>

        <DataTable
          rows={matches}
          columns={matchColumns}
          rowKey={(r) => r.match_id}
          emptyMessage={
            canEdit
              ? "No matched pairs yet. Run reconciliation above."
              : "No matched pairs yet. Ask a clerk or admin to run reconciliation."
          }
        />
      </div>

      <div className="card">
        <div className="card-header">
          <h3 className="card-title">Recent Reconciliation Runs</h3>
        </div>
        <DataTable
          rows={runs}
          columns={runColumns}
          rowKey={(r) => r.run_id}
          emptyMessage="No runs executed yet."
        />
      </div>

      {showManual && (
        <ManualMatchModal onClose={() => setShowManual(false)} onMatched={() => load()} />
      )}
    </div>
  );
}
