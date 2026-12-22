import { useEffect, useState } from "react";
import { RefreshCw, Sparkles } from "lucide-react";
import { briefingApi, DailyBriefing } from "../../api/briefingApi";
import { ErrorBanner } from "../common/ErrorBanner";

function BriefingList({ title, items, empty }: { title: string; items: string[]; empty?: string }) {
  return (
    <div>
      <div style={{ fontSize: 12.5, fontWeight: 600, color: "var(--accent-primary)" }}>{title}</div>
      {items.length > 0 ? (
        <ul style={{ margin: "6px 0 0 18px", padding: 0, fontSize: 13, lineHeight: 1.6 }}>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      ) : (
        <p style={{ margin: "6px 0 0", fontSize: 13, color: "var(--text-muted)" }}>{empty}</p>
      )}
    </div>
  );
}

/** `onRefresh` reloads the whole dashboard, which bumps `refreshKey` and refetches the briefing. */
export function DailyBriefingCard({
  refreshKey,
  onRefresh,
}: {
  refreshKey: number;
  onRefresh: () => void;
}) {
  const [briefing, setBriefing] = useState<DailyBriefing | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    briefingApi
      .daily()
      .then((next) => {
        if (active) setBriefing(next);
      })
      .catch((err: unknown) => {
        if (active) setError(err);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [refreshKey]);

  return (
    <div className="card" style={{ borderLeft: "3px solid var(--accent-primary)" }}>
      <div className="card-header">
        <div>
          <h3 className="card-title" style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Sparkles size={16} color="var(--accent-primary)" />
            Daily AP Briefing
          </h3>
          <p className="card-subtitle">
            {briefing ? `Generated ${new Date(briefing.generated_at).toLocaleString()}` : "Built from live data"}
          </p>
        </div>
        <button type="button" className="btn btn-outline btn-sm" onClick={onRefresh} disabled={loading}>
          <RefreshCw size={14} />
          {loading ? "Refreshing..." : "Refresh"}
        </button>
      </div>

      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      {briefing ? (
        <>
          <p style={{ margin: "0 0 14px", fontSize: 15, fontWeight: 600 }}>{briefing.headline}</p>
          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
              gap: 18,
            }}
          >
            <BriefingList title="Highlights" items={briefing.highlights} />
            <BriefingList title="Risks" items={briefing.risks} empty="No risks flagged" />
            <BriefingList title="Recommended actions" items={briefing.recommended_actions} />
          </div>
        </>
      ) : (
        loading && <p style={{ margin: 0, fontSize: 13, color: "var(--text-muted)" }}>Loading briefing...</p>
      )}
    </div>
  );
}
