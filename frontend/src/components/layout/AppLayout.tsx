import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowLeftRight,
  Bot,
  Building2,
  FileText,
  FileWarning,
  History,
  Landmark,
  LayoutDashboard,
  LogOut,
  Menu,
  Play,
  Upload,
  X,
} from "lucide-react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { dashboardApi } from "../../api/dashboardApi";
import { reconciliationApi } from "../../api/reconciliationApi";
import { useAuth } from "../../context/AuthContext";
import { BrandMark } from "../BrandMark";
import { AssistantDrawer } from "../assistant/AssistantDrawer";
import { ThemeToggle } from "../common/ThemeToggle";
import { PaymentUploadModal } from "../payments/PaymentUploadModal";

const PAGE_HEADERS: Record<string, { title: string; subtitle: string }> = {
  "/dashboard": {
    title: "Executive Dashboard",
    subtitle: "Real-time invoice & bank payment reconciliation pulse",
  },
  "/invoices": {
    title: "Invoices Ledger",
    subtitle: "Manage receivables, statuses, and batch CSV/JSON ingestion",
  },
  "/payments": {
    title: "Bank Payments Ledger",
    subtitle: "Incoming & outgoing bank statement transactions",
  },
  "/reconciliation": {
    title: "Reconciliation Engine",
    subtitle: "Run 6-rule matching, inspect paired records, and link manually",
  },
  "/exceptions": {
    title: "Exceptions Queue",
    subtitle: "Triage discrepancies, attach notes, and export reports",
  },
  "/quarantine": {
    title: "Data Quarantine Inspector",
    subtitle: "Review, edit, and reprocess rows rejected by data contracts",
  },
  "/vendors": {
    title: "Vendors Directory",
    subtitle: "Counterparty invoice volume, exposure, and match rates",
  },
  "/audit-log": {
    title: "Compliance Audit Log",
    subtitle: "Immutable record of user mutations and automated runs",
  },
};

export function AppLayout({
  children,
  onGlobalRefresh,
}: {
  children: React.ReactNode;
  onGlobalRefresh?: () => void;
}) {
  const { user, hasRole, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const [openExceptions, setOpenExceptions] = useState<number>(0);
  const [pendingQuarantine, setPendingQuarantine] = useState<number>(0);
  const [runningRecon, setRunningRecon] = useState(false);
  const [showUploadModal, setShowUploadModal] = useState(false);
  const [showAssistant, setShowAssistant] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [navOpen, setNavOpen] = useState(false);

  // The sidebar is an off-canvas panel on small screens: close it after navigating or on Escape.
  useEffect(() => {
    setNavOpen(false);
  }, [location.pathname]);
  useEffect(() => {
    if (!navOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setNavOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navOpen]);

  const loadCounts = () => {
    dashboardApi
      .summary()
      .then((s) => {
        setOpenExceptions(s.active_exceptions_count);
        setPendingQuarantine(s.quarantine_pending_count);
      })
      .catch(() => {});
  };

  useEffect(() => {
    loadCounts();
  }, [location.pathname]);

  const header = PAGE_HEADERS[location.pathname] ?? {
    title: "ReconFlow",
    subtitle: "Invoice & Payment Reconciliation",
  };

  const initials = (user?.full_name || user?.username || "RF")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const handleRunRecon = async () => {
    setRunningRecon(true);
    setToast(null);
    try {
      const run = await reconciliationApi.run(0.5);
      setToast(
        `Run #${run.run_id} completed: ${run.matched_count} matched invoices, ${run.exception_count} active exceptions.`
      );
      loadCounts();
      onGlobalRefresh?.();
    } catch (err) {
      setToast(err instanceof Error ? err.message : "Failed to run reconciliation");
    } finally {
      setRunningRecon(false);
    }
  };

  return (
    <div className="app-shell">
      <div
        className={`sidebar-backdrop ${navOpen ? "open" : ""}`}
        onClick={() => setNavOpen(false)}
        aria-hidden="true"
      />
      <aside className={`sidebar ${navOpen ? "open" : ""}`} id="app-sidebar" aria-label="Main navigation">
        <div className="sidebar-brand">
          <div className="brand-icon">
            <BrandMark size={30} />
          </div>
          <span>ReconFlow</span>
        </div>

        <nav className="sidebar-nav">
          <div className="nav-section-label">Overview</div>
          <NavLink to="/dashboard" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <span className="nav-item-left">
              <LayoutDashboard size={16} />
              Dashboard
            </span>
          </NavLink>

          <div className="nav-section-label">Ledgers</div>
          <NavLink to="/invoices" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <span className="nav-item-left">
              <FileText size={16} />
              Invoices
            </span>
          </NavLink>
          <NavLink to="/payments" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <span className="nav-item-left">
              <Landmark size={16} />
              Bank Payments
            </span>
          </NavLink>

          <div className="nav-section-label">Workflows</div>
          <NavLink
            to="/reconciliation"
            className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}
          >
            <span className="nav-item-left">
              <ArrowLeftRight size={16} />
              Reconciliation
            </span>
          </NavLink>
          <NavLink to="/exceptions" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <span className="nav-item-left">
              <AlertTriangle size={16} />
              Exceptions
            </span>
            {openExceptions > 0 && <span className="nav-pill rose">{openExceptions}</span>}
          </NavLink>
          <NavLink to="/quarantine" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <span className="nav-item-left">
              <FileWarning size={16} />
              Quarantine
            </span>
            {pendingQuarantine > 0 && <span className="nav-pill amber">{pendingQuarantine}</span>}
          </NavLink>

          <div className="nav-section-label">Directory & Admin</div>
          <NavLink to="/vendors" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <span className="nav-item-left">
              <Building2 size={16} />
              Vendors
            </span>
          </NavLink>
          {hasRole("admin") && (
            <NavLink to="/audit-log" className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
              <span className="nav-item-left">
                <History size={16} />
                Audit Log
              </span>
              <span className="nav-role-tag">Admin</span>
            </NavLink>
          )}
        </nav>

        <div className="sidebar-footer">
          <div className="user-chip">
            <div className="user-avatar">{initials}</div>
            <div className="user-meta">
              <div className="user-name">{user?.full_name || user?.username}</div>
              <div className="user-role">{user?.role}</div>
            </div>
          </div>
          <button
            className="btn btn-outline btn-block btn-sm"
            onClick={() => {
              logout();
              navigate("/");
            }}
          >
            <LogOut size={14} />
            Sign Out
          </button>
        </div>
      </aside>

      <div className="main-area">
        <header className="topbar">
          <button
            type="button"
            className="nav-toggle"
            aria-label={navOpen ? "Close navigation" : "Open navigation"}
            aria-expanded={navOpen}
            aria-controls="app-sidebar"
            onClick={() => setNavOpen((v) => !v)}
          >
            {navOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
          <div className="topbar-title-group">
            <h1 className="topbar-title">{header.title}</h1>
            <span className="topbar-subtitle">{header.subtitle}</span>
          </div>
          <div className="topbar-actions">
            <ThemeToggle />
            <button className="btn btn-outline" aria-label="Ask AI" onClick={() => setShowAssistant(true)}>
              <Bot size={15} />
              <span className="btn-label">Ask AI</span>
            </button>
            {hasRole("clerk") && (
              <>
                <button className="btn btn-outline" aria-label="Upload CSV" onClick={() => setShowUploadModal(true)}>
                  <Upload size={15} />
                  <span className="btn-label">Upload CSV</span>
                </button>
                <button className="btn btn-primary" aria-label="Run Reconciliation" disabled={runningRecon} onClick={handleRunRecon}>
                  <Play size={14} />
                  <span className="btn-label">{runningRecon ? "Running..." : "Run Reconciliation"}</span>
                </button>
              </>
            )}
          </div>
        </header>

        <main className="page-content">
          {toast && (
            <div className="banner info">
              <span>{toast}</span>
              <button className="link-btn" onClick={() => setToast(null)}>
                Dismiss
              </button>
            </div>
          )}
          {children}
        </main>
      </div>

      {showUploadModal && (
        <PaymentUploadModal
          defaultSource="invoice"
          onClose={() => setShowUploadModal(false)}
          onSuccess={() => {
            loadCounts();
            onGlobalRefresh?.();
          }}
        />
      )}

      {showAssistant && <AssistantDrawer onClose={() => setShowAssistant(false)} />}
    </div>
  );
}
