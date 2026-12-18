"""Phase 3 tests: 6-rule SQL + fuzzy reconciliation engine and idempotent re-runs."""
from app.db.seed import seed_sample_data


def test_reconciliation_detects_all_six_exception_categories_and_is_idempotent(
    client, db_engine, seeded_tokens
):
    seed_sample_data(db_engine)
    clerk_h = seeded_tokens["clerk"]
    viewer_h = seeded_tokens["viewer"]

    # Viewer cannot trigger reconciliation
    assert client.post("/api/v1/reconcile/run", headers=viewer_h).status_code == 403

    run1 = client.post("/api/v1/reconcile/run", headers=clerk_h)
    assert run1.status_code == 200
    summary1 = run1.json()
    assert summary1["status"] == "completed"
    assert summary1["total_invoices"] == 30
    assert summary1["total_payments"] == 32

    excs = client.get("/api/v1/exceptions?status=open", headers=viewer_h).json()
    by_cat: dict[str, list[dict]] = {}
    for e in excs:
        by_cat.setdefault(e["category"], []).append(e)

    assert {e["invoice_id"] for e in by_cat["missing_payment"]} == {"INV-001", "INV-015"}
    assert {e["payment_id"] for e in by_cat["unknown_reference"]} == {"P-010", "P-032"}
    assert {e["payment_id"] for e in by_cat["reference_format"]} == {"P-013", "P-017", "P-025"}
    assert {e["payment_id"] for e in by_cat["value_mismatch"]} == {"P-001", "P-026"}
    assert {e["payment_id"] for e in by_cat["duplicate"]} == {"P-015", "P-031"}
    assert {e["payment_id"] for e in by_cat["name_mismatch"]} == {"P-020", "P-028"}

    # Re-running reconciliation produces no duplicate exceptions
    run2 = client.post("/api/v1/reconcile/run", headers=clerk_h)
    assert run2.status_code == 200
    excs_after = client.get("/api/v1/exceptions?status=open", headers=viewer_h).json()
    assert len(excs_after) == len(excs)

    # Now record the missing payment for INV-015 and re-run -> auto-resolves missing_payment
    pay_res = client.post(
        "/api/v1/payments",
        json={
            "payment_id": "P-099",
            "invoice_ref": "INV-015",
            "payer_name": "Zen Office",
            "amount_paid": 2891.42,
            "paid_on": "2027-01-18",
        },
        headers=clerk_h,
    )
    assert pay_res.status_code == 201

    run3 = client.post("/api/v1/reconcile/run", headers=clerk_h)
    assert run3.status_code == 200
    missing_open = client.get(
        "/api/v1/exceptions?status=open&category=missing_payment",
        headers=viewer_h,
    ).json()
    assert {e["invoice_id"] for e in missing_open} == {"INV-001"}

    inv_15 = client.get("/api/v1/invoices/INV-015", headers=viewer_h).json()
    assert inv_15["status"] == "matched"
