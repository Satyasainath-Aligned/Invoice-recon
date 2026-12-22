"""Tests for in-app real-data sync scheduler and /api/v1/sync endpoints."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.services.sync_scheduler import RealDataSyncService


def _fake_nyc_fetcher(limit: int = 200):
    invoices = [
        {
            "invoice_id": "INV-900001",
            "vendor": "Plumbing - Brooklyn",
            "amount": 500.0,
            "due_date": "2026-12-01",
            "status": "open",
            "notes": "NYC test",
        },
        {
            "invoice_id": "INV-900002",
            "vendor": "Util - Bronx",
            "amount": 1000.0,
            "due_date": "2026-12-02",
            "status": "open",
            "notes": "NYC test mismatch",
        },
    ]
    payments = [
        {
            "payment_id": "P-900001",
            "invoice_ref": "INV-900001",
            "payer_name": "Plumbing - Brooklyn",
            "amount_paid": 500.0,
            "paid_on": "2026-12-01",
            "source_file": "nyc-open-data:emrz-5p35",
        },
        {
            "payment_id": "P-900002",
            "invoice_ref": "INV-900002",
            "payer_name": "Util - Bronx",
            "amount_paid": 850.0,
            "paid_on": "2026-12-02",
            "source_file": "nyc-open-data:emrz-5p35",
        },
    ]
    return invoices[:limit], payments[:limit]


def test_sync_endpoints_rbac_and_idempotent_reconcile(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
):
    app = client.app
    app.state.sync_service = RealDataSyncService(
        ingestion_service=app.state.ingestion_service,
        reconciliation_service=app.state.reconciliation_service,
        audit_repo=app.state.audit_repo,
        fetcher=_fake_nyc_fetcher,
        enabled=True,
        interval_hours=24,
        default_limit=200,
    )

    # Auth required
    assert client.get("/api/v1/sync/status").status_code == 401
    assert client.post("/api/v1/sync/run").status_code == 401

    # Viewer can read status, cannot trigger sync
    st = client.get("/api/v1/sync/status", headers=seeded_tokens["viewer"])
    assert st.status_code == 200
    body = st.json()
    assert body["enabled"] is True and body["interval_hours"] == 24
    assert len(body["available_sources"]) == 4
    assert client.post("/api/v1/sync/run", headers=seeded_tokens["viewer"]).status_code == 403

    # Clerk triggers sync -> 1 matched, 1 mismatch exception
    run1 = client.post("/api/v1/sync/run", json={"source": "montgomery_md"}, headers=seeded_tokens["clerk"])
    assert run1.status_code == 200
    b1 = run1.json()
    assert b1["last_status"] == "ok"
    assert b1["last_summary"]["sources"] == ["montgomery_md"]
    assert b1["last_summary"]["fetched_invoices"] == 2
    assert b1["last_summary"]["matched_count"] == 1
    assert b1["last_summary"]["exception_count"] == 1

    # Re-running sync is idempotent (still 2 invoices, 1 matched, 1 exception)
    run2 = client.post("/api/v1/sync/run", json={"source": "montgomery_md"}, headers=seeded_tokens["clerk"])
    assert run2.status_code == 200
    assert run2.json()["last_summary"]["matched_count"] == 1
    assert run2.json()["last_summary"]["exception_count"] == 1
    assert app.state.invoice_repo.count() == 2

    # Unknown source returns 502 error
    bad = client.post("/api/v1/sync/run", json={"source": "nonexistent"}, headers=seeded_tokens["clerk"])
    assert bad.status_code == 502

    # Logged to audit_logs
    logs = app.state.audit_repo.list_recent(limit=20)
    assert any(row["action"] == "sync_real_data" for row in logs)
