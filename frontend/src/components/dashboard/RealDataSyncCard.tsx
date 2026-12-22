import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { syncApi, SyncStatus } from "../../api/syncApi";
import { useAuth } from "../../context/AuthContext";
import { ErrorBanner } from "../common/ErrorBanner";

function formatRelativeCountdown(iso: string, nowMs: number): string {
  const targetMs = new Date(iso).getTime();
  const diffSec = Math.round((targetMs - nowMs) / 1000);
  const timeLabel = new Date(iso).toLocaleString();
  if (diffSec <= 0) return `due now (${timeLabel})`;
  const totalMin = Math.floor(diffSec / 60);
  const hours = Math.floor(totalMin / 60);
  const mins = totalMin % 60;
  if (hours > 0) return `in ${hours}h ${mins}m (${timeLabel})`;
  if (mins > 0) return `in ${mins}m (${timeLabel})`;
  return `in ${diffSec}s (${timeLabel})`;
}

export function RealDataSyncCard({ onSynced }: { onSynced?: () => void }) {
  const { hasRole } = useAuth();
  const [status, setStatus] = useState<SyncStatus | null>(null);
  const [selectedSource, setSelectedSource] = useState<string>("all");
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const loadStatus = () => {
    syncApi
      .status()
      .then((next) => {
        setStatus(next);
        setNowMs(Date.now());
      })
      .catch(() => {});
  };

  useEffect(() => {
    loadStatus();
    const tick = window.setInterval(() => setNowMs(Date.now()), 30_000);
    const poll = window.setInterval(loadStatus, 60_000);
    return () => {
      window.clearInterval(tick);
      window.clearInterval(poll);
    };
  }, []);

  const handleSync = async () => {
    setSyncing(true);
    setError(null);
    try {
      const updated = await syncApi.run(selectedSource);
      setStatus(updated);
      setNowMs(Date.now());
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
      <div className="card-header" style={{ flexWrap: "wrap", gap: 10 }}>
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <h3 className="card-title">Live Data Feeds</h3>
            <span className="badge badge-slate mono">{status.available_sources.length} sources</span>
            <span className={`badge ${badgeTone} mono`}>
              {status.running || syncing
                ? "Syncing..."
                : status.enabled
                  ? `Auto-sync: every ${status.interval_hours}h`
                  : "Manual only"}
            </span>
            {Boolean(status.consecutive_failures && status.consecutive_failures > 0) && (
              <span className="badge badge-high mono">{status.consecutive_failures} failed</span>
            )}
          </div>
          <p className="card-subtitle">
            {status.last_run_at
              ? `Last sync: ${new Date(status.last_run_at).toLocaleString()}`
              : "No in-app sync triggered in this session yet"}
            {status.next_run_at
              ? ` · Next sync: ${formatRelativeCountdown(status.next_run_at, nowMs)}`
              : ""}
            {status.synced_through ? ` · NYC watermark: ${status.synced_through}` : ""}
          </p>
        </div>

        {hasRole("clerk") && (
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <select
              aria-label="Select data source"
              value={selectedSource}
              onChange={(e) => setSelectedSource(e.target.value)}
              disabled={syncing || status.running}
              style={{
                padding: "6px 10px",
                borderRadius: 8,
                border: "1px solid var(--border-subtle)",
                background: "var(--bg-canvas)",
                color: "var(--text-primary)",
                fontSize: 12.5,
              }}
            >
              <option value="all">All ({status.available_sources.length} sources)</option>
              {status.available_sources.map((src) => (
                <option key={src.id} value={src.id}>
                  {src.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              className="btn btn-outline btn-sm"
              onClick={() => void handleSync()}
              disabled={syncing || status.running}
            >
              <RefreshCw size={14} />
              {syncing || status.running ? "Syncing..." : "Sync Data"}
            </button>
          </div>
        )}
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginBottom: status.last_summary || status.last_error ? 10 : 0 }}>
        {status.available_sources.map((src) => (
          <span key={src.id} className="badge badge-slate mono" title={src.description}>
            {src.label} · {src.dataset}
          </span>
        ))}
      </div>

      {error !== null && <ErrorBanner error={error} onDismiss={() => setError(null)} />}

      {status.last_error && (
        <div style={{ fontSize: 12.5, color: "var(--rose)", marginTop: 4 }}>Last error: {status.last_error}</div>
      )}

      {status.last_summary && (
        <div style={{ fontSize: 12.5, color: "var(--text-secondary)" }}>
          Sources: <span className="mono">{status.last_summary.sources.join(", ")}</span> ·{" "}
          <span className="mono">{status.last_summary.fetched_invoices}</span> invoices &{" "}
          <span className="mono">{status.last_summary.fetched_payments}</span> payments ({status.last_summary.trigger}) ·
          Run <span className="mono">#{status.last_summary.run_id}</span>:{" "}
          <span className="mono">{status.last_summary.matched_count}</span> matched,{" "}
          <span className="mono">{status.last_summary.exception_count}</span> exceptions.
        </div>
      )}
    </div>
  );
}
