"""Phase 3 tests: dashboard KPIs, charts, recent activity, and admin audit logs."""
from app.db.seed import seed_sample_data


def test_dashboard_summary_charts_and_audit_logs(client, db_engine, seeded_tokens):
    seed_sample_data(db_engine)
    viewer_h = seeded_tokens["viewer"]
    clerk_h = seeded_tokens["clerk"]
    admin_h = seeded_tokens["admin"]

    assert client.post("/api/v1/reconcile/run", headers=clerk_h).status_code == 200

    summary_res = client.get("/api/v1/dashboard/summary", headers=viewer_h)
    assert summary_res.status_code == 200
    summary = summary_res.json()
    assert summary["total_invoices"] == 30
    assert summary["total_payments"] == 32
    assert summary["matched_invoices"] + summary["open_invoices"] + summary["exception_invoices"] == 30
    assert summary["active_exceptions_count"] > 0
    assert summary["last_run"] is not None
    assert summary["last_run"]["status"] == "completed"

    charts_res = client.get("/api/v1/dashboard/charts", headers=viewer_h)
    assert charts_res.status_code == 200
    charts = charts_res.json()
    assert len(charts["invoice_status_breakdown"]) >= 1
    assert len(charts["exception_category_breakdown"]) == 6
    assert len(charts["top_vendors"]) == 6

    activity_res = client.get("/api/v1/dashboard/recent-activity", headers=viewer_h)
    assert activity_res.status_code == 200
    assert any(a["action"] == "run_reconciliation" for a in activity_res.json())

    # Audit logs endpoint requires admin role
    assert client.get("/api/v1/dashboard/audit-logs", headers=viewer_h).status_code == 403
    assert client.get("/api/v1/dashboard/audit-logs", headers=clerk_h).status_code == 403
    audit_res = client.get("/api/v1/dashboard/audit-logs", headers=admin_h)
    assert audit_res.status_code == 200
    assert len(audit_res.json()) >= 1
