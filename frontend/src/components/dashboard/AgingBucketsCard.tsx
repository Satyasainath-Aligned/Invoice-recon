import { DashboardAging } from "../../types/dashboard";

function fmtMoney(val: number): string {
  return `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function AgingBucketsCard({ aging }: { aging: DashboardAging }) {
  const maxCount = Math.max(1, ...aging.buckets.map((b) => b.count));

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Unpaid Invoice Aging</h3>
          <p className="card-subtitle">
            Open & exception invoices as of <span className="mono">{aging.as_of}</span> ·{" "}
            <span className="mono">{aging.total_unpaid_count}</span> unpaid ({fmtMoney(aging.total_unpaid_amount)})
          </p>
        </div>
        <span className={`badge ${aging.over_90_count > 0 ? "badge-high" : "badge-matched"} mono`}>
          Over 90d: {aging.over_90_count}
        </span>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {aging.buckets.map((b) => {
          const pct = (b.count / maxCount) * 100;
          const tone = b.label === "120+" || b.label === "91-120" ? "rose" : b.label === "61-90" ? "amber" : "";
          return (
            <div
              key={b.label}
              style={{
                display: "grid",
                gridTemplateColumns: "68px 1fr 42px 110px",
                alignItems: "center",
                gap: 12,
                fontSize: 12.5,
              }}
            >
              <span className="mono" style={{ fontWeight: 600 }}>
                {b.label}
              </span>
              <div className="progress-track">
                <div className={`progress-fill ${tone}`} style={{ width: `${pct}%` }} />
              </div>
              <span className="mono" style={{ textAlign: "right", fontWeight: 600 }}>
                {b.count}
              </span>
              <span className="mono" style={{ textAlign: "right", color: "var(--text-muted)" }}>
                {fmtMoney(b.amount)}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
