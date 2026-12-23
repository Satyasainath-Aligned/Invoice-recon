import { useCallback, useEffect, useState } from "react";
import { Database, RefreshCw } from "lucide-react";
import { ragApi, RagStatus } from "../../api/ragApi";
import { useAuth } from "../../context/AuthContext";

function ago(iso: string | null): string {
  if (!iso) return "never";
  const then = new Date(iso.includes("T") || iso.endsWith("Z") ? iso : iso.replace(" ", "T") + "Z").getTime();
  if (Number.isNaN(then)) return "unknown";
  const secs = Math.max(0, Math.round((Date.now() - then) / 1000));
  if (secs < 60) return "just now";
  if (secs < 3600) return `${Math.floor(secs / 60)} min ago`;
  if (secs < 86400) return `${Math.floor(secs / 3600)} h ago`;
  return `${Math.floor(secs / 86400)} d ago`;
}

/** One-line health of the retrieval index the assistant answers from (what it knows, how fresh, how it matches). */
export function KnowledgeStatus() {
  const { hasRole } = useAuth();
  const [status, setStatus] = useState<RagStatus | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setStatus(await ragApi.status());
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const refresh = async () => {
    setBusy(true);
    try {
      await ragApi.reindex(false);
    } catch {
      /* the status below reports the failure */
    } finally {
      await load();
      setBusy(false);
    }
  };

  if (failed || !status) {
    return failed ? (
      <div className="knowledge-status" role="status" data-state="warn">
        <Database size={12} /> Knowledge index unavailable: answers use live counts and docs only
      </div>
    ) : null;
  }

  const problem = status.last_error ?? status.embedder_warning;
  const state = problem ? "warn" : status.stale ? "stale" : "ok";
  const mode = status.semantic ? "semantic embeddings" : "keyword-assisted matching";

  return (
    <div className="knowledge-status" role="status" data-state={state}>
      <Database size={12} aria-hidden />
      <span>
        Knows {status.documents.toLocaleString()} records · {mode} · updated {ago(status.last_indexed_at)}
        {state === "stale" && " · changes pending"}
      </span>
      {problem && <span title={problem}>· issue: {problem.slice(0, 60)}</span>}
      {hasRole("clerk") && (
        <button
          type="button"
          className="knowledge-refresh"
          onClick={() => void refresh()}
          disabled={busy}
          aria-label="Refresh knowledge index"
          title="Refresh knowledge index"
        >
          <RefreshCw size={12} className={busy ? "spin" : undefined} />
        </button>
      )}
    </div>
  );
}
