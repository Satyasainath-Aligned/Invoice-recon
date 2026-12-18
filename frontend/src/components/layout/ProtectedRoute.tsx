import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { UserRole } from "../../types/auth";

export function ProtectedRoute({
  children,
  minRole = "viewer",
}: {
  children: React.ReactNode;
  minRole?: UserRole;
}) {
  const { user, loading, hasRole } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div style={{ padding: 48, textAlign: "center", color: "var(--text-muted)" }}>
        Loading ReconFlow session...
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (!hasRole(minRole)) {
    return (
      <div className="page-content">
        <div className="card">
          <h2 className="card-title">Access Restricted</h2>
          <p className="card-subtitle">
            This view requires the <strong>{minRole}</strong> role or higher.
          </p>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
