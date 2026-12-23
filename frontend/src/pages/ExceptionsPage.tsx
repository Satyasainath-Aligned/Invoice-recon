import { useCallback, useEffect, useState } from "react";
import { Download, Link2 } from "lucide-react";
import { exceptionsApi } from "../api/exceptionsApi";
import { Column, DataTable } from "../components/common/DataTable";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { ProposalsPanel } from "../components/exceptions/ProposalsPanel";
import { StatusBadge } from "../components/common/StatusBadge";
import { ExceptionResolutionModal } from "../components/reconciliation/ExceptionResolutionModal";
import { ManualMatchModal } from "../components/reconciliation/ManualMatchModal";
import { useAuth } from "../context/AuthContext";
import {
  ExceptionCategory,
  ExceptionItem,
  ExceptionSeverity,
  ExceptionStatus,
} from "../types/reconciliation";

export function ExceptionsPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const { hasRole } = useAuth();
  const canEdit = hasRole("clerk");

  const [status, setStatus] = useState<ExceptionStatus | "">("open");
  const [category, setCategory] = useState<ExceptionCategory | "">("");
  const [severity, setSeverity] = useState<ExceptionSeverity | "">("");
  const [search, setSearch] = useState("");
  const [items, setItems] = useState<ExceptionItem[]>([]);
  const [error, setError] = useState<unknown>(null);

  const [triaging, setTriaging] = useState<ExceptionItem | null>(null);
  const [manualSeed, setManualSeed] = useState<{ invoiceId: string; paymentId: string } | null>(
    null
  );

  const load = useCallback(() => {
    exceptionsApi
      .list({
        status: status || undefined,
        category: category || undefined,
        severity: severity || undefined,
        search: search.trim() || undefined,
      })
      .then(setItems)
      .catch(setError);
  }, [status, category, severity, search]);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const columns: Column<ExceptionItem>[] = [
    {
      key: "id",
      header: "ID",
      render: (r) => <span className="mono">#{r.exception_id}</span>,
    },
    {
      key: "severity",
      header: "Severity",
      render: (r) => <StatusBadge value={r.severity} />,
    },
    {
      key: "category",
      header: "Category",
      render: (r) => <span className="mono">{r.category}</span>,
    },
    {
      key: "refs",
      header: "Invoice / Payment",
      render: (r) => (
        <div className="mono" style={{ fontSize: 12.5 }}>
          <span>{r.invoice_id || "—"}</span> / <span>{r.payment_id || "—"}</span>
        </div>
      ),
    },
    {
      key: "detail",
      header: "Detail",
      render: (r) => (
        <div>
          <div>{r.detail}</div>
          {r.resolution_note && (
            <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 2 }}>
              Note: {r.resolution_note}
            </div>
          )}
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (r) => <StatusBadge value={r.status} />,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (r) =>
        canEdit ? (
          <div style={{ display: "flex", gap: 6, justifyContent: "flex-end" }}>
            {(r.category === "missing_payment" || r.category === "unknown_reference") &&
              r.status !== "resolved" && (
                <button
                  className="btn btn-outline btn-sm"
                  onClick={() =>
                    setManualSeed({
                      invoiceId: r.invoice_id || "",
                      paymentId: r.payment_id || "",
                    })
                  }
                >
                  <Link2 size={12} />
                  Match
                </button>
              )}
            <button className="btn btn-outline btn-sm" onClick={() => setTriaging(r)}>
              Triage
            </button>
          </div>
        ) : null,
    },
  ];

  return (
    <>
    <ProposalsPanel canReview={canEdit} onChanged={load} />
    <div className="card">
      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="toolbar">
        <div className="filter-pills">
          {(["open", "under_review", "resolved", "dismissed", ""] as const).map((s) => (
            <button
              key={s || "all"}
              className={`pill-tab ${status === s ? "active" : ""}`}
              onClick={() => setStatus(s)}
            >
              {s ? s.replace("_", " ") : "All"}
            </button>
          ))}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <select
            className="select"
            style={{ width: 175 }}
            value={category}
            onChange={(e) => setCategory(e.target.value as ExceptionCategory | "")}
          >
            <option value="">All categories</option>
            <option value="value_mismatch">value_mismatch</option>
            <option value="missing_payment">missing_payment</option>
            <option value="unknown_reference">unknown_reference</option>
            <option value="reference_format">reference_format</option>
            <option value="duplicate">duplicate</option>
            <option value="name_mismatch">name_mismatch</option>
          </select>

          <select
            className="select"
            style={{ width: 130 }}
            value={severity}
            onChange={(e) => setSeverity(e.target.value as ExceptionSeverity | "")}
          >
            <option value="">All severity</option>
            <option value="high">high</option>
            <option value="medium">medium</option>
            <option value="low">low</option>
          </select>

          <input
            className="input"
            style={{ width: 190 }}
            placeholder="Search ID or detail..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />

          <button
            className="btn btn-outline"
            onClick={() =>
              exceptionsApi.downloadExport("csv", { status, category }).catch(setError)
            }
          >
            <Download size={14} />
            CSV
          </button>
          <button
            className="btn btn-outline"
            onClick={() =>
              exceptionsApi.downloadExport("json", { status, category }).catch(setError)
            }
          >
            <Download size={14} />
            JSON
          </button>
        </div>
      </div>

      <DataTable
        rows={items}
        columns={columns}
        rowKey={(r) => r.exception_id}
        emptyMessage="No exceptions match these filters."
      />

      {triaging && (
        <ExceptionResolutionModal
          exception={triaging}
          onClose={() => setTriaging(null)}
          onUpdated={() => load()}
        />
      )}

      {manualSeed && (
        <ManualMatchModal
          defaultInvoiceId={manualSeed.invoiceId}
          defaultPaymentId={manualSeed.paymentId}
          onClose={() => setManualSeed(null)}
          onMatched={() => load()}
        />
      )}
    </div>
    </>
  );
}
