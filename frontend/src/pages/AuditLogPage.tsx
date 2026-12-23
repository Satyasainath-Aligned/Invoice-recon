import { FormEvent, useCallback, useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import { authApi } from "../api/authApi";
import { apiRequest } from "../api/client";
import { dashboardApi } from "../api/dashboardApi";
import { Column, DataTable } from "../components/common/DataTable";
import { ErrorBanner } from "../components/common/ErrorBanner";
import { StatusBadge } from "../components/common/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { User, UserRole } from "../types/auth";
import { AuditLogItem } from "../types/dashboard";

function CreateUserModal({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const [fullName, setFullName] = useState("");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<UserRole>("viewer");
  const [error, setError] = useState<unknown>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await apiRequest<User>("/api/v1/auth/users", {
        method: "POST",
        body: JSON.stringify({
          full_name: fullName.trim(),
          username: username.trim(),
          email: email.trim(),
          password,
          role,
        }),
      });
      onCreated();
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="overlay">
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby="create-user-title">
        <div className="card-header">
          <div>
            <h3 className="card-title" id="create-user-title">
              Create User
            </h3>
            <p className="card-subtitle">Add an employee with an explicit role</p>
          </div>
          <button type="button" className="link-btn" onClick={onClose}>
            Close
          </button>
        </div>

        <ErrorBanner error={error} onDismiss={() => setError(null)} />

        <form onSubmit={handleSubmit}>
          <label className="field-group">
            <span className="field-label">Full Name</span>
            <input
              className="input"
              required
              maxLength={120}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          </label>
          <label className="field-group">
            <span className="field-label">Username</span>
            <input
              className="input mono"
              required
              minLength={3}
              maxLength={50}
              autoComplete="off"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
            />
          </label>
          <label className="field-group">
            <span className="field-label">Email Address</span>
            <input
              className="input"
              type="email"
              required
              maxLength={255}
              autoComplete="off"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <div className="grid-2">
            <label className="field-group">
              <span className="field-label">Password</span>
              <input
                className="input"
                type="password"
                required
                minLength={8}
                maxLength={128}
                autoComplete="new-password"
                placeholder="Min 8 chars"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            <label className="field-group">
              <span className="field-label">Role</span>
              <select className="select" value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
                <option value="viewer">viewer</option>
                <option value="clerk">clerk</option>
                <option value="admin">admin</option>
              </select>
            </label>
          </div>

          <div style={{ display: "flex", justifyContent: "flex-end", gap: 10 }}>
            <button type="button" className="btn btn-outline" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Creating..." : "Create User"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export function AuditLogPage({ refreshKey = 0 }: { refreshKey?: number }) {
  const { user: currentUser } = useAuth();
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    Promise.all([dashboardApi.auditLogs(50, 0), authApi.listUsers()])
      .then(([l, u]) => {
        setLogs(l);
        setUsers(u);
      })
      .catch(setError);
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  const handleRoleChange = async (userId: number, role: UserRole) => {
    setError(null);
    try {
      await authApi.updateUserRole(userId, role);
      load();
    } catch (err) {
      setError(err);
    }
  };

  const handleStatusToggle = async (u: User) => {
    setError(null);
    try {
      await authApi.updateUserStatus(u.user_id, !u.is_active);
      load();
    } catch (err) {
      setError(err);
    }
  };

  const logColumns: Column<AuditLogItem>[] = [
    {
      key: "created_at",
      header: "Timestamp",
      render: (l) => (
        <span className="mono" style={{ fontSize: 12 }}>
          {new Date(l.created_at).toLocaleString()}
        </span>
      ),
    },
    {
      key: "actor",
      header: "User",
      render: (l) => <strong>{l.actor_username || "system"}</strong>,
    },
    {
      key: "action",
      header: "Action",
      render: (l) => <span className="badge badge-slate mono">{l.action}</span>,
    },
    {
      key: "entity",
      header: "Entity",
      render: (l) => (
        <span className="mono" style={{ fontSize: 12 }}>
          {l.entity_type}:{l.entity_id}
        </span>
      ),
    },
    { key: "summary", header: "Summary", render: (l) => l.summary },
  ];

  const userColumns: Column<User>[] = [
    { key: "username", header: "Username", render: (u) => <span className="mono">{u.username}</span> },
    { key: "full_name", header: "Full Name", render: (u) => u.full_name },
    { key: "email", header: "Email", render: (u) => u.email },
    {
      key: "role",
      header: "Role",
      render: (u) => (
        <select
          className="select"
          style={{ width: 110 }}
          disabled={u.user_id === currentUser?.user_id}
          value={u.role}
          onChange={(e) => handleRoleChange(u.user_id, e.target.value as UserRole)}
        >
          <option value="viewer">viewer</option>
          <option value="clerk">clerk</option>
          <option value="admin">admin</option>
        </select>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (u) => (
        <StatusBadge value={u.is_active ? "matched" : "failed"} />
      ),
    },
    {
      key: "action",
      header: "",
      align: "right",
      render: (u) =>
        u.user_id !== currentUser?.user_id ? (
          <button
            className="btn btn-outline btn-sm"
            onClick={() => handleStatusToggle(u)}
          >
            {u.is_active ? "Deactivate" : "Activate"}
          </button>
        ) : (
          <span style={{ fontSize: 12, color: "var(--text-muted)" }}>You</span>
        ),
    },
  ];

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
      <ErrorBanner error={error} onDismiss={() => setError(null)} />

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">User Accounts &amp; RBAC Roles</h3>
            <p className="card-subtitle">Promote registered viewers or manage account access</p>
          </div>
          <button type="button" className="btn btn-primary btn-sm" onClick={() => setShowCreate(true)}>
            <UserPlus size={14} />
            Create User
          </button>
        </div>
        <DataTable rows={users} columns={userColumns} rowKey={(u) => u.user_id} />
      </div>

      <div className="card">
        <div className="card-header">
          <div>
            <h3 className="card-title">System Audit Trail</h3>
            <p className="card-subtitle">Latest 50 recorded events</p>
          </div>
        </div>
        <DataTable rows={logs} columns={logColumns} rowKey={(l) => l.log_id} />
      </div>

      {showCreate && <CreateUserModal onClose={() => setShowCreate(false)} onCreated={load} />}
    </div>
  );
}
