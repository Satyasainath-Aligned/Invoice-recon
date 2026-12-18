import { useEffect, useState } from "react";
import { invoicesApi } from "../api/invoicesApi";
import { Column, DataTable } from "../components/common/DataTable";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { VendorSummary } from "../types/invoice";

export function VendorsPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const [vendors, setVendors] = useState<VendorSummary[]>([]);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    invoicesApi.listVendors().then(setVendors).catch(setError);
  }, [refreshKey]);

  const columns: Column<VendorSummary>[] = [
    {
      key: "name",
      header: "Vendor",
      render: (v) => <span style={{ fontWeight: 600 }}>{v.name}</span>,
    },
    {
      key: "invoice_count",
      header: "Invoices",
      align: "right",
      render: (v) => <span className="mono">{v.invoice_count}</span>,
    },
    {
      key: "total_amount",
      header: "Total Volume",
      align: "right",
      render: (v) => (
        <span className="mono" style={{ fontWeight: 600 }}>
          ${v.total_amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
        </span>
      ),
    },
    {
      key: "matched_count",
      header: "Matched",
      align: "right",
      render: (v) => <span className="badge badge-matched mono">{v.matched_count}</span>,
    },
    {
      key: "open_count",
      header: "Open",
      align: "right",
      render: (v) => <span className="badge badge-open mono">{v.open_count}</span>,
    },
    {
      key: "exception_count",
      header: "Exception",
      align: "right",
      render: (v) => <span className="badge badge-exception mono">{v.exception_count}</span>,
    },
    {
      key: "rate",
      header: "Match Rate",
      render: (v) => {
        const pct = v.invoice_count > 0 ? Math.round((v.matched_count / v.invoice_count) * 100) : 0;
        return (
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div className="progress-track" style={{ maxWidth: 96 }}>
              <div
                className={`progress-fill ${pct >= 75 ? "" : pct >= 50 ? "amber" : "rose"}`}
                style={{ width: `${pct}%` }}
              />
            </div>
            <span className="mono" style={{ fontSize: 12 }}>
              {pct}%
            </span>
          </div>
        );
      },
    },
  ];

  return (
    <div className="card">
      <ErrorBanner error={error} onDismiss={() => setError(null)} />
      <div className="card-header">
        <div>
          <h3 className="card-title">Counterparty Scorecard</h3>
          <p className="card-subtitle">Automated match rates and active flags per vendor</p>
        </div>
      </div>
      <DataTable
        rows={vendors}
        columns={columns}
        rowKey={(v) => v.vendor_id}
        emptyMessage="No vendors found."
      />
    </div>
  );
}
