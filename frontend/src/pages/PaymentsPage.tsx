import React, { useCallback, useEffect, useState } from "react";
import { Plus, Upload } from "lucide-react";
import { paymentsApi } from "../api/paymentsApi";
import { Column, DataTable } from "../components/common/DataTable";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { Pagination } from "../components/common/Pagination";
import { PaymentUploadModal } from "../components/payments/PaymentUploadModal";
import { useAuth } from "../context/AuthContext";
import { Payment } from "../types/payment";

const LIMIT = 15;

export function PaymentsPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const { hasRole } = useAuth();
  const canEdit = hasRole("clerk");

  const [search, setSearch] = useState("");
  const [paidFrom, setPaidFrom] = useState("");
  const [paidTo, setPaidTo] = useState("");
  const [offset, setOffset] = useState(0);
  const [items, setItems] = useState<Payment[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<unknown>(null);

  const [showUpload, setShowUpload] = useState(false);
  const [showCreate, setShowCreate] = useState(false);

  const [paymentId, setPaymentId] = useState("");
  const [invoiceRef, setInvoiceRef] = useState("");
  const [payerName, setPayerName] = useState("");
  const [amountPaid, setAmountPaid] = useState("");
  const [paidOn, setPaidOn] = useState("2026-12-30");

  const load = useCallback(() => {
    paymentsApi
      .list({
        search: search.trim() || undefined,
        paid_from: paidFrom || undefined,
        paid_to: paidTo || undefined,
        limit: LIMIT,
        offset,
      })
      .then((res) => {
        setItems(res.items);
        setTotal(res.total);
        setError(null);
      })
      .catch(setError);
  }, [search, paidFrom, paidTo, offset]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await paymentsApi.create({
        payment_id: paymentId.trim().toUpperCase(),
        invoice_ref: invoiceRef.trim(),
        payer_name: payerName.trim(),
        amount_paid: Number(amountPaid),
        paid_on: paidOn,
      });
      setShowCreate(false);
      setPaymentId("");
      setInvoiceRef("");
      setPayerName("");
      setAmountPaid("");
      load();
    } catch (err) {
      setError(err);
    }
  };

  const columns: Column<Payment>[] = [
    {
      key: "payment_id",
      header: "Payment ID",
      render: (r) => <span className="mono" style={{ fontWeight: 600 }}>{r.payment_id}</span>,
    },
    {
      key: "invoice_ref",
      header: "Bank Memo / Ref",
      render: (r) => <span className="mono">{r.invoice_ref}</span>,
    },
    { key: "payer_name", header: "Payer Name", render: (r) => r.payer_name },
    {
      key: "amount_paid",
      header: "Amount Paid",
      align: "right",
      render: (r) => (
        <span className="mono" style={{ fontWeight: 600 }}>
          ${r.amount_paid.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
        </span>
      ),
    },
    {
      key: "paid_on",
      header: "Paid On",
      render: (r) => <span className="mono">{r.paid_on}</span>,
    },
    {
      key: "source_file",
      header: "Source",
      render: (r) => (
        <span style={{ color: "var(--text-muted)", fontSize: 12 }}>
          {r.source_file || "manual"}
        </span>
      ),
    },
  ];

  return (
    <div className="card">
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      {!canEdit && (
        <div className="banner info">
          <span>Read-only view: only clerks or admins can record or upload bank payments.</span>
        </div>
      )}

      <div className="toolbar">
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input
            className="input"
            style={{ width: 240 }}
            placeholder="Search payment ID, ref, or payer..."
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setOffset(0);
            }}
          />
          <input
            className="input"
            type="date"
            style={{ width: 140 }}
            value={paidFrom}
            onChange={(e) => {
              setPaidFrom(e.target.value);
              setOffset(0);
            }}
          />
          <input
            className="input"
            type="date"
            style={{ width: 140 }}
            value={paidTo}
            onChange={(e) => {
              setPaidTo(e.target.value);
              setOffset(0);
            }}
          />
        </div>

        {canEdit && (
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn btn-outline" onClick={() => setShowUpload(true)}>
              <Upload size={14} />
              Import Statement
            </button>
            <button className="btn btn-primary" onClick={() => setShowCreate(true)}>
              <Plus size={14} />
              Record Payment
            </button>
          </div>
        )}
      </div>

      <DataTable
        rows={items}
        columns={columns}
        rowKey={(r) => r.payment_id}
        emptyMessage="No bank payments recorded."
      />

      <Pagination total={total} limit={LIMIT} offset={offset} onPageChange={setOffset} />

      {showUpload && (
        <PaymentUploadModal
          defaultSource="payment"
          onClose={() => setShowUpload(false)}
          onSuccess={() => load()}
        />
      )}

      {showCreate && (
        <div className="overlay">
          <div className="modal">
            <div className="card-header">
              <h3 className="card-title">Record Bank Payment</h3>
              <button className="link-btn" onClick={() => setShowCreate(false)}>
                Close
              </button>
            </div>
            <form onSubmit={handleCreate}>
              <div className="grid-2">
                <div className="field-group">
                  <label className="field-label">Payment ID</label>
                  <input
                    className="input mono"
                    required
                    placeholder="P-033"
                    value={paymentId}
                    onChange={(e) => setPaymentId(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label">Invoice Reference</label>
                  <input
                    className="input mono"
                    required
                    placeholder="INV-031"
                    value={invoiceRef}
                    onChange={(e) => setInvoiceRef(e.target.value)}
                  />
                </div>
              </div>
              <div className="field-group">
                <label className="field-label">Payer Name</label>
                <input
                  className="input"
                  required
                  placeholder="Acme Supplies"
                  value={payerName}
                  onChange={(e) => setPayerName(e.target.value)}
                />
              </div>
              <div className="grid-2">
                <div className="field-group">
                  <label className="field-label">Amount Paid ($)</label>
                  <input
                    className="input mono"
                    type="number"
                    step="0.01"
                    min="0"
                    required
                    value={amountPaid}
                    onChange={(e) => setAmountPaid(e.target.value)}
                  />
                </div>
                <div className="field-group">
                  <label className="field-label">Paid On</label>
                  <input
                    className="input"
                    type="date"
                    required
                    value={paidOn}
                    onChange={(e) => setPaidOn(e.target.value)}
                  />
                </div>
              </div>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={() => setShowCreate(false)}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary">
                  Save Payment
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
