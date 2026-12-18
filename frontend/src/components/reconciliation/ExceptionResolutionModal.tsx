import React, { useState } from "react";
import { exceptionsApi } from "../../api/exceptionsApi";
import { ExceptionItem } from "../../types/reconciliation";
import { ErrorBanner } from "../common/ErrorBanner";
import { StatusBadge } from "../common/StatusBadge";

export function ExceptionResolutionModal({
  exception,
  onClose,
  onUpdated,
}: {
  exception: ExceptionItem;
  onClose: () => void;
  onUpdated: (updated: ExceptionItem) => void;
}) {
  const [status, setStatus] = useState<"under_review" | "resolved" | "dismissed">("resolved");
  const [note, setNote] = useState(exception.resolution_note ?? "");
  const [markMatched, setMarkMatched] = useState(Boolean(exception.invoice_id));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const updated = await exceptionsApi.update(exception.exception_id, {
        status,
        resolution_note: note.trim() || null,
        mark_invoice_matched: status === "resolved" ? markMatched : false,
      });
      onUpdated(updated);
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="overlay">
      <div className="modal">
        <div className="card-header">
          <div>
            <h3 className="card-title">
              Triage Exception <span className="mono">#{exception.exception_id}</span>
            </h3>
            <p className="card-subtitle">{exception.detail}</p>
          </div>
          <StatusBadge value={exception.category} />
        </div>

        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        <form onSubmit={handleSubmit}>
          <div className="field-group">
            <label className="field-label">Resolution Action</label>
            <select
              className="select"
              value={status}
              onChange={(e) =>
                setStatus(e.target.value as "under_review" | "resolved" | "dismissed")
              }
            >
              <option value="resolved">Resolve</option>
              <option value="under_review">Mark Under Review</option>
              <option value="dismissed">Dismiss</option>
            </select>
          </div>

          {exception.invoice_id && status === "resolved" && (
            <label
              style={{
                display: "flex",
                alignItems: "center",
                gap: 8,
                marginBottom: 14,
                fontSize: 13,
                cursor: "pointer",
              }}
            >
              <input
                type="checkbox"
                checked={markMatched}
                onChange={(e) => setMarkMatched(e.target.checked)}
              />
              Mark invoice <span className="mono">{exception.invoice_id}</span> as matched
            </label>
          )}

          <div className="field-group">
            <label className="field-label">Resolution Note</label>
            <textarea
              className="textarea"
              rows={3}
              placeholder="e.g. Approved $50 wire fee difference with vendor"
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn btn-outline" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? "Updating..." : "Save Resolution"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
