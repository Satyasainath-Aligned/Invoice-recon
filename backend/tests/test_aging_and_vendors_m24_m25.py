"""Tests for real DB-backed aging buckets (M24) and vendor do_not_contact flag (M25)."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient


def test_dashboard_aging_excludes_matched_and_uses_cr24_buckets(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
):
    as_of = date(2027, 3, 20)
    repo = client.app.state.invoice_repo
    samples = [
        ("INV-001", -1, "open", 100.0),       # not yet
        ("INV-002", 0, "open", 100.0),        # 0-30
        ("INV-003", 30, "open", 100.0),       # 0-30
        ("INV-004", 31, "exception", 200.0),  # 31-60
        ("INV-005", 90, "open", 100.0),       # 61-90
        ("INV-006", 91, "open", 150.0),       # 91-120
        ("INV-007", 120, "exception", 250.0), # 91-120
        ("INV-008", 121, "open", 300.0),      # 120+
        ("INV-009", 200, "matched", 999.0),   # excluded (already matched)
    ]
    for inv_id, age_days, status, amount in samples:
        repo.create(
            {
                "invoice_id": inv_id,
                "vendor": "Zen Office",
                "amount": amount,
                "due_date": as_of - timedelta(days=age_days),
                "status": status,
            }
        )

    assert client.get("/api/v1/dashboard/aging").status_code == 401
    res = client.get(f"/api/v1/dashboard/aging?as_of={as_of.isoformat()}", headers=seeded_tokens["viewer"])
    assert res.status_code == 200
    body = res.json()
    assert body["total_unpaid_count"] == 8
    assert body["total_unpaid_amount"] == 1300.0
    assert body["over_90_count"] == 3
    by_label = {b["label"]: b for b in body["buckets"]}
    assert [b["label"] for b in body["buckets"]] == ["not yet", "0-30", "31-60", "61-90", "91-120", "120+"]
    assert by_label["not yet"]["count"] == 1
    assert by_label["0-30"]["count"] == 2
    assert by_label["31-60"]["count"] == 1
    assert by_label["61-90"]["count"] == 1
    assert by_label["91-120"]["invoice_ids"] == ["INV-006", "INV-007"]
    assert by_label["120+"]["invoice_ids"] == ["INV-008"]


def test_vendor_do_not_contact_rbac_persistence_and_audit(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
):
    client.app.state.invoice_repo.create(
        {
            "invoice_id": "INV-201",
            "vendor": "Acme Supplies",
            "amount": 400.0,
            "due_date": date(2027, 1, 10),
            "status": "open",
        }
    )
    vendors = client.get("/api/v1/vendors", headers=seeded_tokens["viewer"]).json()
    vid = vendors[0]["vendor_id"]
    assert vendors[0]["do_not_contact"] is False

    # Viewer cannot mutate
    assert (
        client.patch(
            f"/api/v1/vendors/{vid}",
            json={"do_not_contact": True},
            headers=seeded_tokens["viewer"],
        ).status_code
        == 403
    )

    # Clerk updates flag and audit log records it
    r = client.patch(
        f"/api/v1/vendors/{vid}",
        json={"do_not_contact": True},
        headers=seeded_tokens["clerk"],
    )
    assert r.status_code == 200 and r.json()["do_not_contact"] is True
    assert client.get(f"/api/v1/vendors/{vid}", headers=seeded_tokens["viewer"]).json()["do_not_contact"] is True

    logs = client.get("/api/v1/dashboard/audit-logs", headers=seeded_tokens["admin"]).json()
    assert any(log["action"] == "vendor.do_not_contact.updated" for log in logs)
    assert (
        client.patch("/api/v1/vendors/9999", json={"do_not_contact": True}, headers=seeded_tokens["clerk"]).status_code
        == 404
    )


def test_vendor_do_not_contact_migration_expand_and_downgrade(tmp_path: Path):
    backend_dir = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{(tmp_path / 'mig.db').as_posix()}", "APP_ENV": "dev"}
    up = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert up.returncode == 0, up.stderr
    down = subprocess.run([sys.executable, "-m", "alembic", "downgrade", "-1"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert down.returncode == 0, down.stderr
    up2 = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=backend_dir, env=env, capture_output=True, text=True)
    assert up2.returncode == 0, up2.stderr
