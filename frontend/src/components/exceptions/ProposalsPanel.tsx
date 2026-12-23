import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  Link2,
  Mail,
  ShieldBan,
  ShieldCheck,
  Wrench,
  XCircle,
} from "lucide-react";
import { Proposal, ProposalStatus, ProposalSummary, ProposalType, proposalsApi } from "../../api/proposalsApi";
import { ErrorBanner } from "../common/ErrorBanner";
import "./ProposalsPanel.css";

const POLL_MS = 30_000;

const TYPE_META: Record<ProposalType, { label: string; icon: JSX.Element }> = {
  resolve_exception: { label: "Resolve exception", icon: <Wrench size={12} /> },
  manual_match: { label: "Manual match", icon: <Link2 size={12} /> },
  vendor_followup: { label: "Vendor follow-up", icon: <Mail size={12} /> },
};

const TABS: { key: ProposalStatus; label: string }[] = [
  { key: "pending", label: "Pending" },
  { key: "approved", label: "Approved" },
  { key: "rejected", label: "Rejected" },
];

function timeAgo(iso: string): string {
  // The API sends UTC timestamps without a zone suffix; without one the browser would read them as local time.
  const utc = /(Z|[+-]\d{2}:?\d{2})$/.test(iso) ? iso : `${iso}Z`;
  const mins = Math.max(0, Math.round((Date.now() - new Date(utc).getTime()) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.round(hours / 24)}d ago`;
}

interface Props {
  canReview: boolean;
  /** Called after an approval so the exceptions table below can refresh. */
  onChanged: () => void;
}

export function ProposalsPanel({ canReview, onChanged }: Props) {
  const [tab, setTab] = useState<ProposalStatus>("pending");
  const [items, setItems] = useState<Proposal[] | null>(null);
  const [summary, setSummary] = useState<ProposalSummary | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [confirming, setConfirming] = useState<{ id: number; action: "approve" | "reject" } | null>(null);
  const [note, setNote] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);
  const [outcome, setOutcome] = useState<Record<number, string>>({});

  const load = useCallback(() => {
    Promise.all([proposalsApi.list({ status: tab }), proposalsApi.summary()])
      .then(([rows, counts]) => {
        setItems(rows);
        setSummary(counts);
      })
      .catch(setError);
  }, [tab]);

  useEffect(() => {
    setItems(null);
    load();
    const timer = window.setInterval(load, POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  function startConfirm(id: number, action: "approve" | "reject") {
    setConfirming({ id, action });
    setNote("");
  }

  async function submit(p: Proposal, action: "approve" | "reject") {
    setBusyId(p.proposal_id);
    try {
      const result =
        action === "approve"
          ? await proposalsApi.approve(p.proposal_id, note)
          : await proposalsApi.reject(p.proposal_id, note);
      setOutcome((o) => ({ ...o, [p.proposal_id]: result.outcome ?? "" }));
      setConfirming(null);
      load();
      if (action === "approve") onChanged();
    } catch (err) {
      setError(err);
      setConfirming(null);
      load(); // the proposal may have been reviewed by someone else; show fresh state
    } finally {
      setBusyId(null);
    }
  }

  const count = (s: ProposalStatus) => summary?.[s] ?? 0;

  return (
    <div className="card proposals-panel" aria-label="Agent proposals">
      <div className="proposals-head">
        <div className="proposals-title">
          <Bot size={16} color="var(--accent-primary)" />
          Agent proposals
        </div>
        <span className="proposals-safety" title="Agents only draft. Nothing changes until a person approves.">
          <ShieldCheck size={13} /> Zero silent writes
        </span>
      </div>
      <p className="proposals-sub">
        AI agents can only draft actions. Each one runs through the deterministic reconciliation services after a
        clerk approves it.
        {summary?.oldest_pending_at && tab === "pending" && count("pending") > 0
          ? ` Oldest waiting ${timeAgo(summary.oldest_pending_at)}.`
          : ""}
      </p>

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="proposals-tabs filter-pills" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.key}
            role="tab"
            aria-selected={tab === t.key}
            className={`pill-tab ${tab === t.key ? "active" : ""}`}
            onClick={() => setTab(t.key)}
          >
            {t.label}
            <span className={`proposals-count ${t.key === "pending" && count("pending") > 0 ? "hot" : ""}`}>
              {count(t.key)}
            </span>
          </button>
        ))}
        {summary && summary.blocked_pending > 0 && (
          <span className="proposal-meta" style={{ marginLeft: "auto" }}>
            <AlertTriangle size={12} style={{ verticalAlign: "-2px" }} /> {summary.blocked_pending} blocked by current
            ledger state
          </span>
        )}
      </div>

      {items === null ? (
        <div className="proposal-list">
          <div className="proposal-skeleton" />
          <div className="proposal-skeleton" />
        </div>
      ) : items.length === 0 ? (
        <div className="proposal-empty">
          {tab === "pending" ? "No drafts waiting for review. You're all caught up." : `No ${tab} proposals yet.`}
        </div>
      ) : (
        <div className="proposal-list">
          {items.map((p) => {
            const blocked = p.status === "pending" && !p.can_approve;
            const meta = TYPE_META[p.proposal_type];
            const isConfirming = confirming?.id === p.proposal_id;
            const busy = busyId === p.proposal_id;
            return (
              <div
                key={p.proposal_id}
                className={`proposal-card ${blocked ? "blocked" : ""} ${p.status !== "pending" ? "done" : ""}`}
              >
                <div className="proposal-row">
                  <span className={`proposal-badge ${p.proposal_type}`}>
                    {meta.icon}
                    {meta.label}
                  </span>
                  <span className="proposal-target mono">
                    {p.target_entity_type} {p.target_entity_id}
                  </span>
                  <span className="proposal-meta">
                    #{p.proposal_id} · {p.created_by_agent} · {timeAgo(p.created_at)}
                  </span>
                </div>

                <p className="proposal-rationale">{p.rationale}</p>

                <div className="proposal-impact">
                  <CheckCircle2 size={13} style={{ marginTop: 2, flexShrink: 0 }} />
                  <span>{p.impact}</span>
                </div>

                {p.warnings.map((w) => (
                  <div key={w.code} className={`proposal-warning ${w.blocking ? "blocking" : ""}`}>
                    {w.code === "do_not_contact" ? (
                      <ShieldBan size={13} style={{ marginTop: 2, flexShrink: 0 }} />
                    ) : (
                      <AlertTriangle size={13} style={{ marginTop: 2, flexShrink: 0 }} />
                    )}
                    <span>{w.message}</span>
                  </div>
                ))}

                <details className="proposal-payload">
                  <summary>Payload</summary>
                  <pre className="mono">{JSON.stringify(p.payload, null, 2)}</pre>
                </details>

                {p.status === "pending" && canReview && (
                  <div className="proposal-actions">
                    {isConfirming ? (
                      <div className="proposal-confirm">
                        <input
                          className="input"
                          autoFocus
                          maxLength={500}
                          placeholder={`Optional note for the audit log (${confirming?.action})`}
                          value={note}
                          onChange={(e) => setNote(e.target.value)}
                        />
                        <button
                          className={`btn btn-sm ${confirming?.action === "approve" ? "btn-approve" : "btn-reject"}`}
                          disabled={busy}
                          onClick={() => submit(p, confirming!.action)}
                        >
                          {busy ? "Working…" : `Confirm ${confirming?.action}`}
                        </button>
                        <button className="btn btn-outline btn-sm" disabled={busy} onClick={() => setConfirming(null)}>
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <>
                        <button
                          className="btn btn-approve btn-sm"
                          disabled={!p.can_approve}
                          title={p.can_approve ? "Run this action" : "Blocked by current ledger state"}
                          onClick={() => startConfirm(p.proposal_id, "approve")}
                        >
                          <CheckCircle2 size={13} /> Approve
                        </button>
                        <button className="btn btn-reject btn-sm" onClick={() => startConfirm(p.proposal_id, "reject")}>
                          <XCircle size={13} /> Reject
                        </button>
                      </>
                    )}
                  </div>
                )}

                {p.status !== "pending" && (
                  <div className="proposal-outcome">
                    {p.status === "approved" ? "Approved" : "Rejected"} by{" "}
                    <strong>{p.reviewed_by_username ?? "unknown"}</strong>
                    {p.reviewed_at ? ` · ${timeAgo(p.reviewed_at)}` : ""}
                    {outcome[p.proposal_id] ? ` — ${outcome[p.proposal_id]}` : ""}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
