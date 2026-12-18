import React, { useState } from "react";
import { invoicesApi } from "../../api/invoicesApi";
import { useAuth } from "../../context/AuthContext";
import { Invoice, InvoiceStatus } from "../../types/invoice";
import { ErrorBanner } from "../common/ErrorBanner";
import { StatusBadge } from "../common/StatusBadge";

export function InvoiceDetailDrawer({
  invoice,
  onClose,
  onUpdated,
}: {
  invoice: Invoice;
  onClose: () => void;
  onUpdated: (updated: Invoice) => void;
}) {
  const { hasRole } = useAuth();
  const canEdit = hasRole("clerk");

  const [status, setStatus] = useState<InvoiceStatus>(invoice.status);
  const [amount, setAmount] = useState<string>(String(invoice.amount));
  const [notes, setNotes] = useState<string>(invoice.notes ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const updated = await invoicesApi.update(invoice.invoice_id, {
        status,
        amount: Number(amount),
        notes: notes.trim() || null,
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
    <div className="drawer-overlay" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="card-header" style={{ marginBottom: 0 }}>
          <div>
            <div className="mono" style={{ fontSize: 18, fontWeight: 700 }}>
              {invoice.invoice_id}
            </div>
            <div style={{ color: "var(--text-muted)", fontSize: 13 }}>{invoice.vendor}</div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <StatusBadge value={invoice.status} />
            <button className="link-btn" onClick={onClose}>
              Close
            </button>
          </div>
        </div>

        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        <div className="card" style={{ padding: 14, background: "var(--bg-canvas)" }}>
          <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5 }}>
            <span style={{ color: "var(--text-muted)" }}>Due Date</span>
            <span className="mono">{invoice.due_date}</span>
          </div>
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              fontSize: 12.5,
              marginTop: 8,
            }}
          >
            <span style={{ color: "var(--text-muted)" }}>Last Updated</span>
            <span>{new Date(invoice.updated_at).toLocaleString()}</span>
          </div>
        </div>

        <form onSubmit={handleSave}>
          <div className="field-group">
            <label className="field-label">Status</label>
            <select
              className="select"
              disabled={!canEdit}
              value={status}
              onChange={(e) => setStatus(e.target.value as InvoiceStatus)}
            >
              <option value="open">open</option>
              <option value="matched">matched</option>
              <option value="exception">exception</option>
            </select>
          </div>
          <div className="field-group">
            <label className="field-label">Amount ($)</label>
            <input
              className="input mono"
              type="number"
              step="0.01"
              min="0"
              disabled={!canEdit}
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </div>
          <div className="field-group">
            <label className="field-label">Notes</label>
            <textarea
              className="textarea"
              rows={4}
              disabled={!canEdit}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          {canEdit && (
            <button type="submit" className="btn btn-primary btn-block" disabled={saving}>
              {saving ? "Saving Changes..." : "Save Invoice Changes"}
            </button>
          )}
        </form>
      </div>
    </div>
  );
}
