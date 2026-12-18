import { StatusBreakdownItem } from "../../types/dashboard";

const STATUS_META: Record<string, { label: string; color: string }> = {
  matched: { label: "Matched", color: "#059669" },
  open: { label: "Open", color: "#d97706" },
  exception: { label: "Exception", color: "#e11d48" },
};

function fmtMoney(val: number): string {
  return `$${val.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function ReconciliationChart({
  items,
  totalInvoices,
  totalAmount,
}: {
  items: StatusBreakdownItem[];
  totalInvoices: number;
  totalAmount: number;
}) {
  const ordered = ["matched", "open", "exception"].map((status) => {
    const found = items.find((i) => i.status === status);
    return found ?? { status, count: 0, amount: 0 };
  });

  const radius = 56;
  const circumference = 2 * Math.PI * radius;
  let accumulated = 0;

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Invoice Status Breakdown</h3>
          <p className="card-subtitle">Distribution across {totalInvoices} ingested invoices</p>
        </div>
        <span className="mono" style={{ fontWeight: 700, fontSize: 13.5 }}>
          {fmtMoney(totalAmount)}
        </span>
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 28, flexWrap: "wrap" }}>
        <svg width={150} height={150} viewBox="0 0 150 150" style={{ flexShrink: 0 }}>
          <circle
            cx="75"
            cy="75"
            r={radius}
            fill="none"
            stroke="var(--bg-subtle)"
            strokeWidth="18"
          />
          {totalInvoices > 0 &&
            ordered.map((item) => {
              const frac = item.count / totalInvoices;
              const dash = frac * circumference;
              const offset = -accumulated * circumference;
              accumulated += frac;
              if (item.count === 0) return null;
              return (
                <circle
                  key={item.status}
                  cx="75"
                  cy="75"
                  r={radius}
                  fill="none"
                  stroke={STATUS_META[item.status].color}
                  strokeWidth="18"
                  strokeDasharray={`${dash} ${circumference}`}
                  strokeDashoffset={offset}
                  transform="rotate(-90 75 75)"
                />
              );
            })}
          <text
            x="75"
            y="71"
            textAnchor="middle"
            fontSize="22"
            fontWeight="700"
            fill="var(--text-primary)"
          >
            {totalInvoices}
          </text>
          <text x="75" y="90" textAnchor="middle" fontSize="11.5" fill="var(--text-muted)">
            Invoices
          </text>
        </svg>

        <div style={{ flex: 1, minWidth: 210, display: "flex", flexDirection: "column", gap: 14 }}>
          {ordered.map((item) => {
            const meta = STATUS_META[item.status];
            return (
              <div
                key={item.status}
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  paddingBottom: 10,
                  borderBottom: "1px solid var(--border-subtle)",
                }}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span
                    style={{
                      width: 9,
                      height: 9,
                      borderRadius: "50%",
                      background: meta.color,
                      display: "inline-block",
                    }}
                  />
                  <span style={{ fontWeight: 600 }}>{meta.label}</span>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
                  <span style={{ color: "var(--text-muted)", fontSize: 12.5 }}>{item.count} inv</span>
                  <span className="mono" style={{ fontWeight: 600 }}>
                    {fmtMoney(item.amount)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
