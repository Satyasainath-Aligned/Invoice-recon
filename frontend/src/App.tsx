import { useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./components/layout/AppLayout";
import { ProtectedRoute } from "./components/layout/ProtectedRoute";
import { AuthProvider } from "./context/AuthContext";
import { AuditLogPage } from "./pages/AuditLogPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ExceptionsPage } from "./pages/ExceptionsPage";
import { IngestionQuarantinePage } from "./pages/IngestionQuarantinePage";
import { InvoicesPage } from "./pages/InvoicesPage";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { PaymentsPage } from "./pages/PaymentsPage";
import { ReconciliationPage } from "./pages/ReconciliationPage";
import { RegisterPage } from "./pages/RegisterPage";
import { VendorsPage } from "./pages/VendorsPage";

function ProtectedShell({
  children,
  minRole = "viewer",
  refreshKey,
  onRefresh,
}: {
  children: React.ReactNode;
  minRole?: "viewer" | "clerk" | "admin";
  refreshKey: number;
  onRefresh: () => void;
}) {
  void refreshKey;
  return (
    <ProtectedRoute minRole={minRole}>
      <AppLayout onGlobalRefresh={onRefresh}>{children}</AppLayout>
    </ProtectedRoute>
  );
}

export function App() {
  const [refreshKey, setRefreshKey] = useState(0);
  const bump = () => setRefreshKey((k) => k + 1);

  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />

          <Route
            path="/dashboard"
            element={
              <ProtectedShell refreshKey={refreshKey} onRefresh={bump}>
                <DashboardPage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />
          <Route
            path="/invoices"
            element={
              <ProtectedShell refreshKey={refreshKey} onRefresh={bump}>
                <InvoicesPage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />
          <Route
            path="/payments"
            element={
              <ProtectedShell refreshKey={refreshKey} onRefresh={bump}>
                <PaymentsPage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />
          <Route
            path="/reconciliation"
            element={
              <ProtectedShell refreshKey={refreshKey} onRefresh={bump}>
                <ReconciliationPage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />
          <Route
            path="/exceptions"
            element={
              <ProtectedShell refreshKey={refreshKey} onRefresh={bump}>
                <ExceptionsPage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />
          <Route
            path="/quarantine"
            element={
              <ProtectedShell refreshKey={refreshKey} onRefresh={bump}>
                <IngestionQuarantinePage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />
          <Route
            path="/vendors"
            element={
              <ProtectedShell refreshKey={refreshKey} onRefresh={bump}>
                <VendorsPage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />
          <Route
            path="/audit-log"
            element={
              <ProtectedShell minRole="admin" refreshKey={refreshKey} onRefresh={bump}>
                <AuditLogPage refreshKey={refreshKey} />
              </ProtectedShell>
            }
          />

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
