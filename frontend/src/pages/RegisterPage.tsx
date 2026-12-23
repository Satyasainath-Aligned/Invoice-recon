import React, { useState } from "react";
import { LoaderCircle, Lock, Mail, User, UserRound } from "lucide-react";
import { BrandMark } from "../components/BrandMark";
import { AuthShowcase } from "../components/auth/AuthShowcase";
import { Link, useNavigate } from "react-router-dom";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { ThemeToggle } from "../components/common/ThemeToggle";
import { useAuth } from "../context/AuthContext";

const BENEFITS = [
  "New accounts start with safe, view-only access",
  "See match rates, open exposure and exceptions at a glance",
  "Admins can promote trusted staff at any time",
];

export function RegisterPage() {
  const { register, login } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (password !== confirmPassword) {
      setError(new Error("Passwords do not match."));
      return;
    }
    setLoading(true);
    try {
      await register({
        full_name: fullName.trim(),
        username: username.trim(),
        email: email.trim(),
        password,
      });
      await login({ username_or_email: username.trim(), password });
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

          <h2 style={{ margin: "0 0 4px", fontSize: 20 }}>Create your account</h2>
          <p style={{ margin: "0 0 16px", color: "var(--text-muted)", fontSize: 13 }}>
            New accounts start with <span className="badge badge-slate">viewer</span> permissions.
          </p>

          <ErrorBanner error={error} onDismiss={() => setError(null)} />

          <form onSubmit={handleSubmit}>
            <div className="field-group">
              <label className="field-label" htmlFor="register-name">
                Full Name
              </label>
              <div className="login-input">
                <UserRound size={16} aria-hidden="true" />
                <input
                  id="register-name"
                  autoComplete="name"
                  className="input"
                  required
                  placeholder="Maya Patel"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </div>
            </div>

            <div className="field-group">
              <label className="field-label" htmlFor="register-username">
                Username
              </label>
              <div className="login-input">
                <User size={16} aria-hidden="true" />
                <input
                  id="register-username"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  className="input"
                  required
                  minLength={3}
                  placeholder="maya.patel"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </div>
            </div>

            <div className="field-group">
              <label className="field-label" htmlFor="register-email">
                Email Address
              </label>
              <div className="login-input">
                <Mail size={16} aria-hidden="true" />
                <input
                  id="register-email"
                  autoComplete="email"
                  className="input"
                  type="email"
                  required
                  placeholder="maya@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
            </div>

            <div className="grid-2">
              <div className="field-group">
                <label className="field-label" htmlFor="register-password">
                  Password
                </label>
                <div className="login-input">
                  <Lock size={16} aria-hidden="true" />
                  <input
                    id="register-password"
                    autoComplete="new-password"
                    className="input"
                    type="password"
                    required
                    minLength={8}
                    placeholder="Min 8 chars"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                </div>
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="register-confirm">
                  Confirm Password
                </label>
                <div className="login-input">
                  <Lock size={16} aria-hidden="true" />
                  <input
                    id="register-confirm"
                    autoComplete="new-password"
                    className="input"
                    type="password"
                    required
                    minLength={8}
                    placeholder="Repeat it"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                  />
                </div>
              </div>
            </div>

            <button type="submit" className="btn btn-primary btn-block login-submit" disabled={loading}>
              {loading && <LoaderCircle size={16} className="login-spin" aria-hidden="true" />}
              {loading ? "Creating account..." : "Create Account"}
            </button>
          </form>

          <div style={{ marginTop: 14, textAlign: "center", fontSize: 13, color: "var(--text-muted)" }}>
            Already have an account?{" "}
            <Link to="/login" className="link-btn">
              Sign in
            </Link>
          </div>
        </div>
      </div>

      <AuthShowcase
        headline="Built for finance teams that"
        highlight="verify every dollar."
        benefits={BENEFITS}
      />
    </div>
  );
}
