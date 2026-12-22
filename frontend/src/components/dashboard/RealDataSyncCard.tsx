import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { syncApi, SyncStatus } from "../../api/syncApi";
import { useAuth } from "../../context/AuthContext";
import { ErrorBanner } from "../common/ErrorBanner";

export function RealDataSyncCard({ onSynced }: { onSynced?: () => void }) {
  const { hasRole } = useAuth();
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const loadStatus = () => {
    syncApi
      .status()
      .then(setStatus)
      .catch(() => {});
  };

  useEffect(() => {
    loadStatus();
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      const updated = await syncApi.run();
      setStatus(updated);
      onSynced?.();
    } catch (err) {
      setError(err);
      loadStatus();
    } finally {
      setSyncing(false);
    }
  };

  if (!status) return null;

  const badgeTone =
    status.last_status === "error"
      ? "badge-high"
      : status.running || syncing
        ? "badge-open"
        : status.enabled
          ? "badge-matched"
          : "badge-slate";

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <h3 className="card-title">Live Data Feed</h3>
            <span className="badge badge-slate mono">{status.source}</span>
            <span className={`badge ${badgeTone} mono`}>
              {status.running || syncing
                ? "Syncing..."
                : status.enabled
                  ? `Auto-sync: every ${status.interval_hours}h`
                  : "Manual only"}
            </span>
          </div>
          <p className="card-subtitle">
            {status.last_run_at
              ? `Last sync: ${new Date(status.last_run_at).toLocaleString()}`
              : "No in-app sync triggered in this session yet"}
            {status.next_run_at ? ` · Next scheduled: ${new Date(status.next_run_at).toLocaleString()}` : ""}
          </p>
        </div>

        {hasRole("clerk") && (
          <button
            type="button"
            className="btn btn-outline btn-sm"
            onClick={() => void handleSync()}
            disabled={syncing || status.running}
          >
            <RefreshCw size={14} />
            {syncing || status.running ? "Syncing..." : "Sync NYC Data"}
          </button>
        )}
      </div>

      {error !== null && <ErrorBanner error={error} onDismiss={() => setError(null)} />}

      {status.last_error && (
        <div style={{ fontSize: 12.5, color: "var(--rose)", marginTop: 4 }}>Last error: {status.last_error}</div>
      )}

      {status.last_summary && (
        <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
          <span className="mono">{status.last_summary.fetched_invoices}</span> invoices &{" "}
          <span className="mono">{status.last_summary.fetched_payments}</span> payments fetched ({status.last_summary.trigger}) ·
          Run <span className="mono">#{status.last_summary.run_id}</span>:{" "}
          <span className="mono">{status.last_summary.matched_count}</span> matched,{" "}
          <span className="mono">{status.last_summary.exception_count}</span> exceptions.
        </div>
      )}
    </div>
  );
}
