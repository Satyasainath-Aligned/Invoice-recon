import { Link } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { AuditLogItem } from "../../types/dashboard";

function dotColor(action: string): string {
  if (action.includes("resolved") || action.includes("manual_match")) return "var(--emerald)";
  if (action.includes("ingest") || action.includes("upload")) return "var(--amber)";
  if (action.includes("discard") || action.includes("dismissed")) return "var(--rose)";
  return "var(--accent-primary)";
}

export function RecentActivityFeed({ items }: { items: AuditLogItem[] }) {
  const { hasRole } = useAuth();

  return (
    <div className="card">
      <div className="card-header">
        <div>
          <h3 className="card-title">Recent Activity Feed</h3>
          <p className="card-subtitle">Latest reconciliation & ledger actions</p>
        </div>
        {hasRole("admin") && (
          <Link to="/audit-log" className="link-btn">
            Audit Log
          </Link>
        )}
      </div>

      {items.length === 0 ? (
        <div style={{ color: "var(--text-muted)", fontSize: 13 }}>No activity recorded yet.</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {items.map((item) => (
            <div
              key={item.log_id}
              style={{
                display: "flex",
                gap: 10,
                paddingBottom: 10,
                borderBottom: "1px solid var(--border-subtle)",
              }}
            >
              <span
                style={{
                  width: 8,
                  height: 8,
                  borderRadius: "50%",
                  background: dotColor(item.action),
                  marginTop: 6,
                  flexShrink: 0,
                }}
              />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 13, color: "var(--text-primary)" }}>
                  <strong>{item.actor_username || "system"}</strong> — {item.summary}
                </div>
                <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 2 }}>
                  {new Date(item.created_at).toLocaleString()}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
