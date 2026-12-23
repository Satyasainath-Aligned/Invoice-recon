import React, { useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { BrandMark } from "../components/BrandMark";
import { Link, useNavigate } from "react-router-dom";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { useAuth } from "../context/AuthContext";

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
    <div className="auth-split">
      <div className="auth-form-pane">
        <div className="auth-card">
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 18 }}>
            <div className="brand-icon">
              <BrandMark size={30} />
            </div>
            <span style={{ fontSize: 18, fontWeight: 700 }}>ReconFlow</span>
          </div>

          <h2 style={{ margin: "0 0 4px", fontSize: 20 }}>Create your account</h2>
          <p style={{ margin: "0 0 18px", color: "var(--text-muted)", fontSize: 13 }}>
            New accounts start with <span className="badge badge-slate">viewer</span> permissions.
          </p>

          <ErrorBanner error={error} onDismiss={() => setError(null)} />

          <form onSubmit={handleSubmit}>
            <div className="field-group">
              <label className="field-label">Full Name</label>
              <input
                className="input"
                required
                placeholder="Maya Patel"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label className="field-label">Username</label>
              <input
                className="input mono"
                required
                minLength={3}
                placeholder="maya.patel"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label className="field-label">Email Address</label>
              <input
                className="input"
                type="email"
                required
                placeholder="maya@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div className="grid-2">
              <div className="field-group">
                <label className="field-label">Password</label>
                <input
                  className="input"
                  type="password"
                  required
                  minLength={8}
                  placeholder="Min 8 chars"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <div className="field-group">
                <label className="field-label">Confirm Password</label>
                <input
                  className="input"
                  type="password"
                  required
                  minLength={8}
                  placeholder="Repeat password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                />
              </div>
            </div>

            <button type="submit" className="btn btn-primary btn-block" disabled={loading}>
              {loading ? "Creating account..." : "Create Account"}
            </button>
          </form>

          <div style={{ marginTop: 16, textAlign: "center", fontSize: 13, color: "var(--text-muted)" }}>
            Already have an account?{" "}
            <Link to="/login" className="link-btn">
              Sign in
            </Link>
          </div>
        </div>
      </div>

      <div className="auth-showcase">
        <h2 style={{ margin: 0, fontSize: 28, lineHeight: 1.25 }}>
          Built for finance teams that verify every dollar.
        </h2>
        <div style={{ display: "flex", flexDirection: "column", gap: 12, fontSize: 14, opacity: 0.92 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <CheckCircle2 size={18} color="#34d399" />
            <span>Least-privilege Viewer role assigned automatically on signup</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <CheckCircle2 size={18} color="#34d399" />
            <span>Instant visibility into match rates, open exposure, and exceptions</span>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <CheckCircle2 size={18} color="#34d399" />
            <span>Admins can promote trusted staff to Clerk or Admin anytime</span>
          </div>
        </div>
      </div>
    </div>
  );
}
