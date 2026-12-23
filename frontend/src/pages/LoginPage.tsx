import React, { useState } from "react";
import { Eye, EyeOff, LoaderCircle, Lock, User } from "lucide-react";
import { BrandMark } from "../components/BrandMark";
import { AuthShowcase } from "../components/auth/AuthShowcase";
import { Link, useNavigate } from "react-router-dom";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { ThemeToggle } from "../components/common/ThemeToggle";
import { useAuth } from "../context/AuthContext";

const BENEFITS = [
  "Bad rows are caught before they reach your ledger",
  "Matches invoices even when vendor names differ",
  "Every match and override is logged",
];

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
    <div className="auth-split login-page">
      <div className="login-theme">
        <ThemeToggle />
      </div>
      <div className="auth-form-pane">
        <div className="auth-card">
          <div className="login-card-head">
            <div className="brand-icon">
              <BrandMark size={30} />
            </div>
            <span>ReconFlow</span>
          </div>

          <h2 style={{ margin: "0 0 4px", fontSize: 20 }}>Sign in to your workspace</h2>
          <p style={{ margin: "0 0 16px", color: "var(--text-muted)", fontSize: 13 }}>
            Enter your username or email to continue.
          </p>

          <ErrorBanner error={error} onDismiss={() => setError(null)} />

          <form onSubmit={handleSubmit}>
            <div className="field-group">
              <label className="field-label" htmlFor="login-identifier">
                Username or Email
              </label>
              <div className="login-input">
                <User size={16} aria-hidden="true" />
                <input
                  id="login-identifier"
                  className="input"
                  required
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  placeholder="Username or email"
                  value={identifier}
                  onChange={(e) => setIdentifier(e.target.value)}
                />
              </div>
            </div>

            <div className="field-group">
              <label className="field-label" htmlFor="login-password">
                Password
              </label>
              <div className="login-input">
                <Lock size={16} aria-hidden="true" />
                <input
                  id="login-password"
                  className="input"
                  type={showPassword ? "text" : "password"}
                  required
                  autoComplete="current-password"
                  placeholder="Enter password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  className="login-reveal"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  onClick={() => setShowPassword((v) => !v)}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="btn btn-primary btn-block login-submit"
              disabled={loading}
            >
              {loading && <LoaderCircle size={16} className="login-spin" aria-hidden="true" />}
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>

          <div style={{ marginTop: 14, textAlign: "center", fontSize: 13, color: "var(--text-muted)" }}>
            New to ReconFlow?{" "}
            <Link to="/register" className="link-btn">
              Create an account
            </Link>
          </div>
        </div>
      </div>

      <AuthShowcase
        headline="Close your invoice ledger with"
        highlight="zero spreadsheet guesswork."
        benefits={BENEFITS}
      />
    </div>
  );
}
