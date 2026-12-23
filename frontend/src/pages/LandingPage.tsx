import {
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowLeftRight,
  ArrowRight,
  FileText,
  FileWarning,
  LogIn,
  ShieldCheck,
} from "lucide-react";
import { useRef } from "react";
import { Link } from "react-router-dom";
import { BrandMark } from "../components/BrandMark";
import { ThemeToggle } from "../components/common/ThemeToggle";
import { useAuth } from "../context/AuthContext";
import { useCountUp, useReveal, useSmoothScroll } from "../hooks/useLanding";

const PIPELINE_STEPS = [
  {
    step: "1. Ingest",
    icon: FileText,
    tone: "indigo",
    desc: "Drag-and-drop CSV or JSON batches — or auto-sync 4 live public feeds — with immediate accepted vs. quarantined counts.",
  },
  {
    step: "2. Validate",
    icon: FileWarning,
    tone: "amber",
    desc: "Strict data-contract checks catch negative amounts or out-of-window due dates and route them safely to Quarantine.",
  },
  {
    step: "3. Match",
    icon: ArrowLeftRight,
    tone: "emerald",
    desc: "Pair invoices and payments via Exact 100%, Normalised 90%, or configurable tolerance thresholds ($0.50).",
  },
  {
    step: "4. Triage",
    icon: AlertTriangle,
    tone: "rose",
    desc: "Resolve value mismatches, link orphan payments manually, or export exception queues to CSV and JSON.",
  },
] as const;

const HEADLINE = "Reconcile invoices and bank feeds with deterministic precision.".split(" ");

const FEEDS = [
  "NYC HPD violations",
  "Open Payments",
  "Procurement feeds",
  "Bank statements",
  "CSV uploads",
  "JSON batches",
  "Audit trail",
  "Role-scoped access",
];

function Stat({ to, suffix = "", decimals = 0, label }: { to: number; suffix?: string; decimals?: number; label: string }) {
  const { ref, value } = useCountUp(to);
  return (
    <div className="landing-stat" data-reveal>
      <span ref={ref} className="landing-stat-num mono">
        {value.toFixed(decimals)}
        {suffix}
      </span>
      <span className="landing-stat-label">{label}</span>
    </div>
  );
}

export function LandingPage() {
  const { user } = useAuth();
  const primaryHref = user ? "/dashboard" : "/login";
  const primaryLabel = user ? "Open Dashboard" : "Sign In";

  const pageRef = useRef<HTMLDivElement>(null);
  const scrollTo = useSmoothScroll(pageRef);
  useReveal(pageRef);

  return (
    <div className="landing-page" ref={pageRef}>
      <div className="landing-progress" aria-hidden="true" />
      <div className="landing-aurora" aria-hidden="true" />

      {/* Top Navbar */}
      <header className="landing-nav">
        <div className="landing-container landing-nav-inner">
          <Link to="/" className="landing-brand">
            <div className="brand-icon">
              <BrandMark size={30} />
            </div>
            <span>ReconFlow</span>
          </Link>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <ThemeToggle />
            {!user && (
              <Link to="/register" className="btn btn-outline btn-sm">
                Create Account
              </Link>
            )}
            <Link to={primaryHref} className="btn btn-primary btn-sm">
              {primaryLabel}
              <ArrowRight size={14} />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section */}
      <section className="landing-hero">
        <div className="landing-container landing-hero-grid">
          <div className="landing-hero-copy">
            <span className="landing-eyebrow" data-reveal>
              <span className="landing-live-dot" /> Live reconciliation workspace
            </span>
            <h1 className="landing-title" aria-label={HEADLINE.join(" ")}>
              {HEADLINE.map((w, i) => (
                <span className="landing-word" key={i} aria-hidden="true">
                  <span style={{ animationDelay: `${120 + i * 70}ms` }}>{w}&nbsp;</span>
                </span>
              ))}
            </h1>
            <p className="landing-subtitle" data-reveal>
              Automated invoice matching, quarantine validation, live multi-source sync, and
              audit-ready exception triage in one workspace.
            </p>
            <div className="landing-cta-row" data-reveal>
              <Link to={primaryHref} className="btn btn-primary landing-btn-lg">
                <LogIn size={16} />
                {user ? "Open Workspace" : "Sign In to Workspace"}
              </Link>
              <button type="button" onClick={() => scrollTo("#pipeline")} className="btn btn-outline landing-btn-lg">
                Scroll to Explore
                <ArrowDown size={15} />
              </button>
            </div>
          </div>

          {/* Tilted Match Preview Card (drifts with scroll) */}
          <div className="landing-hero-visual" aria-hidden="true">
            <div className="landing-match-card">
              <div className="landing-match-header">
                <span className="landing-match-title">Automated Match</span>
                <span className="badge badge-matched">● Exact 100%</span>
              </div>

              <div className="landing-match-body">
                <div className="landing-doc-tile">
                  <div className="landing-doc-top">
                    <span className="mono landing-doc-id invoice">INV-031</span>
                    <span className="landing-doc-kind">Invoice</span>
                  </div>
                  <div className="landing-doc-meta">Kite Logistics</div>
                  <div className="mono landing-doc-amount">$2,042.89</div>
                </div>

                <div className="landing-connector">
                  <span className="landing-connector-line" />
                  <span className="landing-connector-dot" />
                  <span className="landing-connector-line" />
                </div>

                <div className="landing-doc-tile">
                  <div className="landing-doc-top">
                    <span className="mono landing-doc-id payment">P-031</span>
                    <span className="landing-doc-kind">Bank Feed</span>
                  </div>
                  <div className="landing-doc-meta">Ref: INV031</div>
                  <div className="mono landing-doc-amount">$2,042.89</div>
                </div>
              </div>

              <div className="landing-verified-pill">
                <ShieldCheck size={14} />
                Audit Trail Verified
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Running marquee of what flows through ReconFlow */}
      <div className="landing-marquee" aria-hidden="true">
        <div className="landing-marquee-track">
          {[...FEEDS, ...FEEDS].map((f, i) => (
            <span key={i} className="landing-marquee-item">
              <span className="landing-marquee-dot" />
              {f}
            </span>
          ))}
        </div>
      </div>

      <div className="landing-band">
        {/* Numbers that count up on scroll */}
        <section className="landing-container landing-stats">
          <Stat to={4} label="live public feeds synced" />
          <Stat to={100} suffix="%" label="deterministic matching" />
          <Stat to={6} label="exception rules triaged" />
          <Stat to={3} label="role-scoped access levels" />
        </section>

        {/* Four-Stage Reconciliation Pipeline: the line draws itself as you scroll */}
        <section id="pipeline" className="landing-container landing-section">
          <div className="landing-section-head" data-reveal>
            <h2 className="landing-h2">Four-stage reconciliation pipeline</h2>
            <p className="landing-section-sub">
              Every uploaded or synced ledger moves through deterministic validation, matching, and
              exception triage before touching your general ledger.
            </p>
          </div>

          <div className="landing-pipeline-grid">
            <div className="landing-pipeline-line" aria-hidden="true" />
            {PIPELINE_STEPS.map(({ step, icon: Icon, tone, desc }, i) => (
              <div
                key={step}
                className="landing-step-card"
                data-reveal
                style={{ transitionDelay: `${i * 90}ms` }}
              >
                <div className={`landing-step-icon ${tone}`}>
                  <Icon size={18} />
                </div>
                <h3 className="landing-step-title">{step}</h3>
                <p className="landing-step-desc">{desc}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Feature Previews: Exception Triage + Quarantine Inspector */}
        <section className="landing-container landing-section landing-preview-grid">
          <div className="landing-feature-card" data-reveal>
            <div className="landing-feature-head">
              <div>
                <h3 className="landing-feature-title">6-Rule Exception Triage</h3>
                <p className="landing-feature-sub">
                  Every discrepancy is categorized automatically so clerks can resolve or manually
                  pair open items in seconds.
                </p>
              </div>
              <span className="badge badge-high">12 Active</span>
            </div>

            <div className="landing-mock-list">
              <div className="landing-mock-row">
                <div className="landing-mock-left">
                  <span className="landing-dot rose" />
                  <div>
                    <div className="mono landing-mock-id">INV-015 · P-010</div>
                    <div className="landing-mock-meta">Paid $2,786.56 vs $2,836.56</div>
                  </div>
                </div>
                <span className="badge badge-high mono">value_mismatch</span>
              </div>

              <div className="landing-mock-row">
                <div className="landing-mock-left">
                  <span className="landing-dot amber" />
                  <div>
                    <div className="mono landing-mock-id">INV-022 · Zen Office</div>
                    <div className="landing-mock-meta">Past due 6 days · $1,420.00</div>
                  </div>
                </div>
                <span className="badge badge-medium mono">missing_payment</span>
              </div>
            </div>
          </div>

          <div className="landing-feature-card" data-reveal style={{ transitionDelay: "110ms" }}>
            <div className="landing-feature-head">
              <div>
                <h3 className="landing-feature-title">Data Quarantine Inspector</h3>
                <p className="landing-feature-sub">
                  Invalid CSV rows are isolated with field-level validation messages so you can fix
                  and reprocess inline.
                </p>
              </div>
              <span className="badge badge-medium">Zero Ledger Pollution</span>
            </div>

            <div className="landing-quarantine-box">
              <div className="landing-quarantine-top">
                <span className="mono" style={{ fontSize: 12.5, fontWeight: 600 }}>
                  Row #14 · dec_payments.csv
                </span>
                <span className="badge badge-high">Rejected</span>
              </div>
              <div className="landing-quarantine-err mono">
                <AlertCircle size={14} />
                <span>amount: Input should be &gt;= 0 (-240.00)</span>
              </div>
              <div className="landing-quarantine-actions">
                <Link to={primaryHref} className="btn btn-outline btn-sm">
                  Discard
                </Link>
                <Link to={primaryHref} className="btn landing-btn-soft btn-sm">
                  Fix &amp; Reprocess
                </Link>
              </div>
            </div>
          </div>
        </section>

        {/* RBAC Call-to-Action Banner */}
        <section className="landing-container landing-section">
          <div className="landing-cta-banner" data-reveal>
            <div>
              <h2 className="landing-banner-title">Built for finance teams with role-scoped controls</h2>
              <p className="landing-banner-sub">
                Sign in as a Viewer for read-only reporting, a Clerk to run reconciliations and
                triage exceptions, or an Admin to inspect the full mutation audit log.
              </p>
            </div>
            <Link to={primaryHref} className="btn btn-primary landing-btn-lg" style={{ flexShrink: 0 }}>
              {user ? "Go to Dashboard" : "Sign In to ReconFlow"}
              <ArrowRight size={15} />
            </Link>
          </div>
        </section>
      </div>

      {/* Footer */}
      <footer className="landing-footer">
        <div className="landing-container landing-footer-inner">
          <div style={{ fontSize: 13, color: "var(--text-muted)" }}>
            <strong style={{ color: "var(--text-primary)" }}>ReconFlow</strong> · Invoice &amp; Bank
            Payment Reconciliation
          </div>
          <div className="landing-footer-links">
            <Link to="/login">Sign In</Link>
            <Link to="/register">Create Account</Link>
            <Link to="/dashboard">Executive Dashboard</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
