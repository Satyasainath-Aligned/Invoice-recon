import React, { useCallback, useEffect, useState } from "react";
import { pipelineApi } from "../api/pipelineApi";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { StatusBadge } from "../components/common/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { QuarantineRecord, QuarantineStatus } from "../types/payment";

export function IngestionQuarantinePage({ refreshKey = 0 }: { refreshKey?: number }) {
  const { hasRole } = useAuth();
  const canEdit = hasRole("clerk");

  const [status, setStatus] = useState<QuarantineStatus | "">("pending");
  const [sourceType, setSourceType] = useState<"invoice" | "payment" | "">("");
  const [items, setItems] = useState<QuarantineRecord[]>([]);
  const [error, setError] = useState<unknown>(null);

  const [editing, setEditing] = useState<QuarantineRecord | null>(null);
  const [jsonText, setJsonText] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const load = useCallback(() => {
    pipelineApi
      .listQuarantine({ status, source_type: sourceType })
      .then(setItems)
      .catch(setError);
  }, [status, sourceType]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const openEditor = (record: QuarantineRecord) => {
    setEditing(record);
    setJsonText(JSON.stringify(record.raw_payload, null, 2));
  };

  const handleReprocess = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editing) return;
    setError(null);
    setSubmitting(true);
    try {
      const parsed = JSON.parse(jsonText);
      await pipelineApi.reprocess(editing.quarantine_id, parsed);
      setEditing(null);
      load();
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleDiscard = async (id: number) => {
    setError(null);
    try {
      await pipelineApi.discard(id);
      load();
    } catch (err) {
      setError(err);
    }
  };

  return (
    <div className="card">
      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="toolbar">
        <div className="filter-pills">
          {(["pending", "reprocessed", "discarded", ""] as const).map((s) => (
            <button
              key={s || "all"}
              className={`pill-tab ${status === s ? "active" : ""}`}
              onClick={() => setStatus(s)}
            >
              {s || "All"}
            </button>
          ))}
        </div>

        <select
          className="select"
          style={{ width: 170 }}
          value={sourceType}
          onChange={(e) => setSourceType(e.target.value as "invoice" | "payment" | "")}
        >
          <option value="">All sources</option>
          <option value="invoice">Invoice batches</option>
          <option value="payment">Bank payments</option>
        </select>
      </div>

      {items.length === 0 ? (
        <div style={{ padding: 28, textAlign: "center", color: "var(--text-muted)" }}>
          No quarantined rows in this view.
        </div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {items.map((item) => (
            <div
              key={item.quarantine_id}
              style={{
                border: "1px solid var(--border-subtle)",
                borderRadius: 10,
                padding: 14,
                background: "var(--bg-subtle)",
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                  marginBottom: 8,
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span className="mono" style={{ fontWeight: 700 }}>
                    #{item.quarantine_id}
                  </span>
                  <span className="badge badge-slate">{item.source_type}</span>
                  <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    batch {item.batch_id}
                  </span>
                  <StatusBadge value={item.status} />
                </div>

                {canEdit && item.status === "pending" && (
                  <div style={{ display: "flex", gap: 8 }}>
                    <button className="btn btn-outline btn-sm" onClick={() => openEditor(item)}>
                      Edit &amp; Reprocess
                    </button>
                    <button
                      className="btn btn-danger-outline btn-sm"
                      onClick={() => handleDiscard(item.quarantine_id)}
                    >
                      Discard
                    </button>
                  </div>
                )}
              </div>

              <div
                style={{
                  padding: "8px 10px",
                  borderRadius: 6,
                  background: "var(--rose-soft)",
                  color: "var(--rose)",
                  fontSize: 12.5,
                  marginBottom: 8,
                }}
              >
                {item.errors}
              </div>

              <pre
                className="mono"
                style={{
                  margin: 0,
                  fontSize: 12,
                  color: "var(--text-secondary)",
                  overflowX: "auto",
                }}
              >
                {JSON.stringify(item.raw_payload)}
              </pre>
            </div>
          ))}
        </div>
      )}

      {editing && (
        <div className="overlay">
          <div className="modal">
            <div className="card-header">
              <div>
                <h3 className="card-title">Fix &amp; Reprocess Row #{editing.quarantine_id}</h3>
                <p className="card-subtitle">{editing.errors}</p>
              </div>
              <button className="link-btn" onClick={() => setEditing(null)}>
                Close
              </button>
            </div>

            <form onSubmit={handleReprocess}>
              <div className="field-group">
                <label className="field-label">Corrected JSON Payload</label>
                <textarea
                  className="textarea mono"
                  rows={8}
                  value={jsonText}
                  onChange={(e) => setJsonText(e.target.value)}
                />
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={() => setEditing(null)}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={submitting}>
                  {submitting ? "Reprocessing..." : "Validate & Load"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
