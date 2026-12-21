import { useCallback, useEffect, useState } from "react";
import { Plus, Upload } from "lucide-react";
import { invoicesApi } from "../api/invoicesApi";
import { Column, DataTable } from "../components/common/DataTable";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { Pagination } from "../components/common/Pagination";
import { StatusBadge } from "../components/common/StatusBadge";
import { InvoiceDetailDrawer } from "../components/invoices/InvoiceDetailDrawer";
import { InvoiceFormModal } from "../components/invoices/InvoiceFormModal";
import { PaymentUploadModal } from "../components/payments/PaymentUploadModal";
import { useAuth } from "../context/AuthContext";
import { Invoice, InvoiceStatus } from "../types/invoice";

const LIMIT = 15;

export function InvoicesPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const { hasRole } = useAuth();
  const canEdit = hasRole("clerk");

  const [status, setStatus] = useState<InvoiceStatus | "">("");
  const [search, setSearch] = useState("");
  const [dueFrom, setDueFrom] = useState("");
  const [dueTo, setDueTo] = useState("");
  const [offset, setOffset] = useState(0);

  const [items, setItems] = useState<Invoice[]>([]);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<unknown>(null);

  const [selected, setSelected] = useState<Invoice | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [showUpload, setShowUpload] = useState(false);

  const load = useCallback(() => {
    invoicesApi
      .list({
        status: status || undefined,
        search: search.trim() || undefined,
        due_from: dueFrom || undefined,
        due_to: dueTo || undefined,
        limit: LIMIT,
        offset,
      })
      .then((res) => {
        setItems(res.items);
        setTotal(res.total);
        setError(null);
      })
      .catch(setError);
  }, [status, search, dueFrom, dueTo, offset]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const columns: Column<Invoice>[] = [
    {
      key: "invoice_id",
      header: "Invoice ID",
      render: (r) => <span className="mono" style={{ fontWeight: 600 }}>{r.invoice_id}</span>,
    },
    { key: "vendor", header: "Vendor", render: (r) => r.vendor },
    {
      key: "amount",
      header: "Amount",
      align: "right",
      render: (r) => (
        <span className="mono" style={{ fontWeight: 600 }}>
          ${r.amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
        </span>
      ),
    },
    {
      key: "due_date",
      header: "Due Date",
      render: (r) => <span className="mono">{r.due_date}</span>,
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <StatusBadge value={r.status} />,
    },
    {
      key: "notes",
      header: "Notes",
      render: (r) => (
        <span style={{ color: "var(--text-muted)", fontSize: 12.5 }}>
          {r.notes ? r.notes.slice(0, 48) : "—"}
        </span>
      ),
    },
  ];

  return (
    <div className="card">
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      {!canEdit && (
        <div className="banner info">
          <span>Read-only view: only clerks or admins can create or upload invoices.</span>
        </div>
      )}

      <div className="toolbar">
        <div className="filter-pills">
          {(["", "open", "matched", "exception"] as const).map((s) => (
            <button
              key={s || "all"}
              className={`pill-tab ${status === s ? "active" : ""}`}
              onClick={() => {
                setStatus(s);
                setOffset(0);
              }}
            >
              {s ? s[0].toUpperCase() + s.slice(1) : "All"}
            </button>
          ))}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <input
            className="input"
            style={{ width: 210 }}
            placeholder="Search invoice ID or vendor..."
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
            title="Due from"
            value={dueFrom}
            onChange={(e) => {
              setDueFrom(e.target.value);
              setOffset(0);
            }}
          />
          <input
            className="input"
            type="date"
            style={{ width: 140 }}
            title="Due to"
            value={dueTo}
            onChange={(e) => {
              setDueTo(e.target.value);
              setOffset(0);
            }}
          />
          {canEdit && (
            <>
              <button className="btn btn-outline" onClick={() => setShowUpload(true)}>
                <Upload size={14} />
                Upload CSV/JSON
              </button>
              <button className="btn btn-primary" onClick={() => setShowCreate(true)}>
                <Plus size={14} />
                New Invoice
              </button>
            </>
          )}
        </div>
      </div>

      <DataTable
        rows={items}
        columns={columns}
        rowKey={(r) => r.invoice_id}
        onRowClick={(row) => setSelected(row)}
        emptyMessage="No invoices match the current filter."
      />

      <Pagination total={total} limit={LIMIT} offset={offset} onPageChange={setOffset} />

      {selected && (
        <InvoiceDetailDrawer
          invoice={selected}
          onClose={() => setSelected(null)}
          onUpdated={() => load()}
        />
      )}

      {showCreate && (
        <InvoiceFormModal onClose={() => setShowCreate(false)} onCreated={() => load()} />
      )}

      {showUpload && (
        <PaymentUploadModal
          defaultSource="invoice"
          onClose={() => setShowUpload(false)}
          onSuccess={() => load()}
        />
      )}
    </div>
  );
}
