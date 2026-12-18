import { Link } from "react-router-dom";
import { ExceptionBreakdownItem } from "../../types/dashboard";

const ALL_CATEGORIES = [
  { key: "value_mismatch", tone: "rose" },
  { key: "missing_payment", tone: "rose" },
  { key: "unknown_reference", tone: "amber" },
  { key: "reference_format", tone: "blue" },
  { key: "duplicate", tone: "amber" },
  { key: "name_mismatch", tone: "blue" },
];

export function ExceptionBreakdownChart({ items }: { items: ExceptionBreakdownItem[] }) {
  const byCat = new Map(items.map((i) => [i.category, i]));
  const rows = ALL_CATEGORIES.map((c) => ({
    category: c.key,
    tone: c.tone,
    open_count: byCat.get(c.key)?.open_count ?? 0,
    total_count: byCat.get(c.key)?.total_count ?? 0,
  }));

  const maxCount = Math.max(1, ...rows.map((r) => r.open_count));

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Exceptions by Category</h3>
          <p className="card-subtitle">6-rule engine active triage breakdown</p>
        </div>
        <Link to="/exceptions" className="link-btn">
          View Queue
        </Link>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        {rows.map((row) => {
          const pct = Math.round((row.open_count / maxCount) * 100);
          return (
            <div key={row.category}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  marginBottom: 4,
                  fontSize: 12.5,
                }}
              >
                <span className="mono">{row.category}</span>
                <span className="mono" style={{ fontWeight: 600 }}>
                  {row.open_count}
                </span>
              </div>
              <div className="progress-track">
                <div
                  className={`progress-fill ${row.tone}`}
                  style={{ width: `${row.open_count > 0 ? Math.max(6, pct) : 0}%` }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
