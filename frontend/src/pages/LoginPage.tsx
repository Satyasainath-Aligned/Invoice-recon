import React, { useState } from "react";
import { CheckCircle2, Eye, EyeOff, Landmark } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { useAuth } from "../context/AuthContext";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await login({ username_or_email: identifier, password });
      navigate("/dashboard");
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="auth-split">
      <div className="auth-form-pane">
        <div className="auth-card">
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 18 }}>
            <div className="brand-icon">
              <Landmark size={17} />
            </div>
            <span style={{ fontSize: 18, fontWeight: 700 }}>ReconFlow</span>
          </div>

          <h2 style={{ margin: "0 0 4px", fontSize: 20 }}>Sign in to your workspace</h2>
          <p style={{ margin: "0 0 18px", color: "var(--text-muted)", fontSize: 13 }}>
            Enter your username or email to access reconciliation ledgers.
          </p>

          <ErrorBanner error={error} onDismiss={() => setError(null)} />

          <form onSubmit={handleSubmit}>
            <div className="field-group">
              <label className="field-label">Username or Email</label>
              <input
                className="input"
                required
                placeholder="clerk or clerk@reconcile.local"
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label className="field-label">Password</label>
              <div style={{ position: "relative" }}>
                <input
                  className="input"
                  type={showPassword ? "text" : "password"}
                  required
                  placeholder="••••••••"
                  style={{ paddingRight: 36 }}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  style={{
                    position: "absolute",
                    right: 10,
                    top: "50%",
                    transform: "translateY(-50%)",
                    background: "none",
                    border: "none",
                    cursor: "pointer",
                    color: "var(--text-muted)",
                  }}
                >
                  {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-primary btn-block"
              disabled={loading}
              style={{ marginTop: 6 }}
            >
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <div
            style={{
              marginTop: 16,
              padding: "10px 12px",
              borderRadius: 8,
              background: "var(--bg-canvas)",
              border: "1px solid var(--border-subtle)",
              fontSize: 12,
              color: "var(--text-secondary)",
            }}
          >
            <strong>Demo accounts:</strong> <span className="mono">admin</span> /{" "}
            <span className="mono">AdminPass123!</span> · <span className="mono">clerk</span> /{" "}
            <span className="mono">ClerkPass123!</span> · <span className="mono">viewer</span> /{" "}
            <span className="mono">ViewerPass123!</span>
          </div>

          <div style={{ marginTop: 16, textAlign: "center", fontSize: 13, color: "var(--text-muted)" }}>
            New to ReconFlow?{" "}
            <Link to="/register" className="link-btn">
              Create an account
            </Link>
          </div>
        </div>
      </div>

      <div className="auth-showcase">
        <div
          style={{
            background: "rgba(255,255,255,0.08)",
            border: "1px solid rgba(255,255,255,0.16)",
            borderRadius: 12,
            padding: 20,
            maxWidth: 440,
          }}
        >
          <div style={{ fontSize: 11.5, textTransform: "uppercase", letterSpacing: "0.08em", opacity: 0.75 }}>
            Automated Bank Match Preview
          </div>
          <div
            className="mono"
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              marginTop: 12,
              fontSize: 14,
            }}
          >
            <span>INV-016 ↔ P-025</span>
            <span style={{ color: "#34d399", fontWeight: 700 }}>$2,042.09 · Matched</span>
          </div>
        </div>

        <h2 style={{ margin: 0, fontSize: 28, lineHeight: 1.25 }}>
          Close your invoice ledger with zero spreadsheet guesswork.
        </h2>

        <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 14, opacity: 0.92 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <CheckCircle2 size={18} color="#34d399" />
            <span>Data contract validation with isolated Quarantine recovery</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <CheckCircle2 size={18} color="#34d399" />
            <span>6-rule SQL &amp; fuzzy vendor matching engine</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <CheckCircle2 size={18} color="#34d399" />
            <span>Immutable RBAC audit trail for every match &amp; override</span>
          </div>
        </div>
      </div>
    </div>
  );
}
