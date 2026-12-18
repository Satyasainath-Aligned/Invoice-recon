import React, { useState } from "react";
import { invoicesApi } from "../../api/invoicesApi";
import { Invoice, InvoiceStatus } from "../../types/invoice";
import { ErrorBanner } from "../common/ErrorBanner";

export function InvoiceFormModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (invoice: Invoice) => void;
}) {
  const [invoiceId, setInvoiceId] = useState("");
  const [vendor, setVendor] = useState("");
  const [amount, setAmount] = useState("");
  const [dueDate, setDueDate] = useState("2026-12-30");
  const [status, setStatus] = useState<InvoiceStatus>("open");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const created = await invoicesApi.create({
        invoice_id: invoiceId.trim().toUpperCase(),
        vendor: vendor.trim(),
        amount: Number(amount),
        due_date: dueDate,
        status,
        notes: notes.trim() || null,
      });
      onCreated(created);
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
            <h3 className="card-title">Create New Invoice</h3>
            <p className="card-subtitle">Follows the INV-XXX contract rules</p>
          </div>
          <button className="link-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        <form onSubmit={handleSubmit}>
          <div className="field-group">
            <label className="field-label">Invoice ID (e.g. INV-031)</label>
            <input
              className="input mono"
              required
              placeholder="INV-031"
              value={invoiceId}
              onChange={(e) => setInvoiceId(e.target.value)}
            />
          </div>
          <div className="field-group">
            <label className="field-label">Vendor Name</label>
            <input
              className="input"
              required
              placeholder="Acme Supplies"
              value={vendor}
              onChange={(e) => setVendor(e.target.value)}
            />
          </div>
          <div className="grid-2">
            <div className="field-group">
              <label className="field-label">Amount ($)</label>
              <input
                className="input mono"
                type="number"
                step="0.01"
                min="0"
                required
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label className="field-label">Due Date</label>
              <input
                className="input"
                type="date"
                required
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
            </div>
          </div>
          <div className="field-group">
            <label className="field-label">Initial Status</label>
            <select
              className="select"
              value={status}
              onChange={(e) => setStatus(e.target.value as InvoiceStatus)}
            >
              <option value="open">open</option>
              <option value="matched">matched</option>
              <option value="exception">exception</option>
            </select>
          </div>
          <div className="field-group">
            <label className="field-label">Notes (optional)</label>
            <textarea
              className="textarea"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn btn-outline" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Creating..." : "Create Invoice"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
