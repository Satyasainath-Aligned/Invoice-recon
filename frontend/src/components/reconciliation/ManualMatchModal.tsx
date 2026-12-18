import React, { useState } from "react";
import { reconciliationApi } from "../../api/reconciliationApi";
import { ReconciliationMatch } from "../../types/reconciliation";
import { ErrorBanner } from "../common/ErrorBanner";

export function ManualMatchModal({
  defaultInvoiceId = "",
  defaultPaymentId = "",
  onClose,
  onMatched,
}: {
  defaultInvoiceId?: string;
  defaultPaymentId?: string;
  onClose: () => void;
  onMatched: (match: ReconciliationMatch) => void;
}) {
  const [invoiceId, setInvoiceId] = useState(defaultInvoiceId);
  const [paymentId, setPaymentId] = useState(defaultPaymentId);
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const match = await reconciliationApi.manualMatch({
        invoice_id: invoiceId.trim().toUpperCase(),
        payment_id: paymentId.trim().toUpperCase(),
        note: note.trim() || null,
      });
      onMatched(match);
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="overlay">
      <div className="modal">
        <div className="card-header">
          <div>
            <h3 className="card-title">Manual Invoice ↔ Payment Match</h3>
            <p className="card-subtitle">
              Links an open invoice to an orphan bank payment and resolves missing/unknown flags
            </p>
          </div>
          <button className="link-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        <form onSubmit={handleSubmit}>
          <div className="grid-2">
            <div className="field-group">
              <label className="field-label">Invoice ID</label>
              <input
                className="input mono"
                required
                placeholder="INV-015"
                value={invoiceId}
                onChange={(e) => setInvoiceId(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label className="field-label">Bank Payment ID</label>
              <input
                className="input mono"
                required
                placeholder="P-010"
                value={paymentId}
                onChange={(e) => setPaymentId(e.target.value)}
              />
            </div>
          </div>

          <div className="field-group">
            <label className="field-label">Audit Note</label>
            <textarea
              className="textarea"
              rows={2}
              placeholder="Confirmed bank memo reference with finance team"
              value={note}
              onChange={(e) => setNote(e.target.value)}
            />
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn btn-outline" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Linking..." : "Confirm Manual Match"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
