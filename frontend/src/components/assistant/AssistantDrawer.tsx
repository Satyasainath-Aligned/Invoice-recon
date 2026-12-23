import { FormEvent, Fragment, ReactNode, useEffect, useState } from "react";
import { Bot, Send, ShieldCheck, Sparkles, Trash2, X } from "lucide-react";
import { assistantApi, AssistantResponse } from "../../api/assistantApi";
import { ErrorBanner } from "../common/ErrorBanner";
import { KnowledgeStatus } from "./KnowledgeStatus";

function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="mono"
          style={{
            background: "var(--bg-subtle)",
            border: "1px solid var(--border-subtle)",
            borderRadius: 4,
            padding: "1px 5px",
            fontSize: 11.5,
          }}
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function FormattedMessage({ text }: { text: string }) {
  const lines = text.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let bullets: string[] = [];

  const flushBullets = (keyPrefix: string) => {
    if (bullets.length === 0) return;
    blocks.push(
      <ul
        key={`${keyPrefix}-ul`}
        style={{ margin: "4px 0 6px", paddingLeft: 18, display: "flex", flexDirection: "column", gap: 3 }}
      >
        {bullets.map((item, i) => (
          <li key={i}>{renderInline(item)}</li>
        ))}
      </ul>
    );
    bullets = [];
  };

  lines.forEach((raw, idx) => {
    const line = raw.trim();
    if (!line) {
      flushBullets(`l${idx}`);
      return;
    }
    const bulletMatch = line.match(/^(?:[-*•]|\d+\.)\s+(.+)$/);
    if (bulletMatch) {
      bullets.push(bulletMatch[1]);
      return;
    }
    flushBullets(`l${idx}`);
    const headingMatch = line.match(/^#{1,4}\s+(.+)$/);
    if (headingMatch) {
      blocks.push(
        <div key={`h${idx}`} style={{ fontWeight: 700, fontSize: 12.5, marginTop: blocks.length ? 8 : 0, marginBottom: 2 }}>
          {renderInline(headingMatch[1])}
        </div>
      );
      return;
    }
    blocks.push(
      <div key={`p${idx}`} style={{ marginTop: blocks.length ? 4 : 0 }}>
        {renderInline(line)}
      </div>
    );
  });
  flushBullets("end");
  return <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>{blocks}</div>;
}

interface ChatMessage {
  role: "user" | "assistant";
  text: string;
  meta?: AssistantResponse;
}

const SUGGESTIONS = [
  "How many open invoices are there?",
  "Summarize our live dashboard KPIs",
  "List open exceptions",
  "Which vendor has the most open exceptions?",
  "What did each data source bring in and how do they compare?",
  "Why must we exclude invoices.status as a leak column in our problem card?",
];

export function AssistantDrawer({ onClose }: { onClose: () => void }) {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let active = true;
    assistantApi
      .history(50)
      .then((items) => {
        if (!active) return;
        setMessages(
          items.map((item) => ({
            role: item.role,
            text: item.content,
            meta: item.meta ?? undefined,
          }))
        );
      })
      .catch((err) => {
        if (active) setError(err);
      })
      .finally(() => {
        if (active) setLoadingHistory(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleClear = async () => {
    if (loading || messages.length === 0) return;
    setError(null);
    try {
      await assistantApi.clearHistory();
      setMessages([]);
    } catch (err) {
      setError(err);
    }
  };

  const sendQuestion = async (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed || loading) return;
    setError(null);
    setQuestion("");
    setMessages((prev) => [...prev, { role: "user", text: trimmed }]);
    setLoading(true);
    try {
      const res = await assistantApi.ask(trimmed);
      setMessages((prev) => [...prev, { role: "assistant", text: res.answer, meta: res }]);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendQuestion(question);
  };

  return (
    <div
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 60,
        background: "rgba(15, 23, 42, 0.35)",
        display: "flex",
        justifyContent: "flex-end",
      }}
      onClick={onClose}
    >
      <aside
        role="dialog"
        aria-label="AI Reconciliation Assistant"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: "min(460px, 100vw)",
          height: "100%",
          background: "var(--bg-surface)",
          borderLeft: "1px solid var(--border-subtle)",
          display: "flex",
          flexDirection: "column",
          boxShadow: "-8px 0 30px rgba(15, 23, 42, 0.14)",
        }}
      >
        <div
          style={{
            padding: "16px 20px",
            borderBottom: "1px solid var(--border-subtle)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div className="brand-icon">
              <Bot size={16} />
            </div>
            <div>
              <div style={{ fontWeight: 700, fontSize: 14.5 }}>ReconFlow AI Assistant</div>
              <div style={{ fontSize: 11.5, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 4 }}>
                <ShieldCheck size={12} />
                Read-only SQL tools · PII redaction · Guardrails
              </div>
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
            {messages.length > 0 && (
              <button
                type="button"
                className="btn btn-outline btn-sm"
                onClick={() => void handleClear()}
                aria-label="Clear chat history"
                title="Clear chat history"
                disabled={loading}
              >
                <Trash2 size={14} />
              </button>
            )}
            <button className="btn btn-outline btn-sm" onClick={onClose} aria-label="Close assistant">
              <X size={15} />
            </button>
          </div>
        </div>

        <KnowledgeStatus />

        <div style={{ flex: 1, overflowY: "auto", padding: 18, display: "flex", flexDirection: "column", gap: 12 }}>
          {error !== null && <ErrorBanner error={error} onDismiss={() => setError(null)} />}

          {!loadingHistory && messages.length === 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <div style={{ fontSize: 13, color: "var(--text-muted)", display: "flex", alignItems: "center", gap: 6 }}>
                <Sparkles size={14} />
                Try asking about live invoices, exceptions, KPIs, or docs:
              </div>
              {SUGGESTIONS.map((s) => (
                <button
                  key={s}
                  type="button"
                  className="btn btn-outline btn-sm"
                  style={{ justifyContent: "flex-start", textAlign: "left", whiteSpace: "normal" }}
                  onClick={() => void sendQuestion(s)}
                >
                  {s}
                </button>
              ))}
            </div>
          )}

          {messages.map((m, idx) => (
            <div
              key={idx}
              style={{
                alignSelf: m.role === "user" ? "flex-end" : "flex-start",
                maxWidth: "90%",
                padding: "10px 13px",
                borderRadius: 10,
                background: m.role === "user" ? "var(--accent-primary)" : "var(--bg-canvas)",
                color: m.role === "user" ? "#fff" : "var(--text-primary)",
                border: m.role === "user" ? "none" : "1px solid var(--border-subtle)",
                fontSize: 13,
                lineHeight: 1.5,
              }}
            >
              {m.role === "assistant" ? (
                <FormattedMessage text={m.text} />
              ) : (
                <div style={{ whiteSpace: "pre-wrap" }}>{m.text}</div>
              )}
              {m.meta && (
                <div style={{ marginTop: 8, display: "flex", flexWrap: "wrap", gap: 6, fontSize: 11 }}>
                  <span className="badge badge-slate mono">{m.meta.model}</span>
                  {m.meta.tools.map((t) => (
                    <span key={t} className="badge badge-open mono">
                      tool: {t}
                    </span>
                  ))}
                  {m.meta.sources.map((src) => (
                    <span key={src} className="badge badge-matched mono">
                      {src}
                    </span>
                  ))}
                  {m.meta.redacted.length > 0 && (
                    <span className="badge badge-medium mono">redacted: {m.meta.redacted.join(", ")}</span>
                  )}
                  <span className="badge badge-slate mono">
                    {m.meta.cached ? "cached · 0 ms" : `${m.meta.latency_ms} ms`}
                  </span>
                  <span className="badge badge-slate mono" title="Trace ID">
                    #{m.meta.trace_id}
                  </span>
                </div>
              )}
            </div>
          ))}

          {loadingHistory && (
            <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>Loading saved conversation...</div>
          )}

          {loading && (
            <div style={{ fontSize: 12.5, color: "var(--text-muted)" }}>Querying live tools & model...</div>
          )}
        </div>

        <form
          onSubmit={handleSubmit}
          style={{
            padding: 14,
            borderTop: "1px solid var(--border-subtle)",
            display: "flex",
            gap: 8,
          }}
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask about invoices, exceptions, or docs..."
            maxLength={500}
            style={{
              flex: 1,
              padding: "9px 12px",
              borderRadius: 8,
              border: "1px solid var(--border-subtle)",
              fontSize: 13,
              background: "var(--bg-canvas)",
              color: "var(--text-primary)",
            }}
          />
          <button className="btn btn-primary" type="submit" disabled={loading || question.trim().length < 3}>
            <Send size={14} />
            Ask
          </button>
        </form>
      </aside>
    </div>
  );
}
