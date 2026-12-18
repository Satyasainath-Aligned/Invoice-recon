"""Phase 3 tests: manual matching, exception resolution lifecycle, and CSV/JSON export."""
from app.db.seed import seed_sample_data


def test_manual_match_exception_resolution_and_export(client, db_engine, seeded_tokens):
    seed_sample_data(db_engine)
    clerk_h = seeded_tokens["clerk"]
    viewer_h = seeded_tokens["viewer"]

    assert client.post("/api/v1/reconcile/run", headers=clerk_h).status_code == 200

    # Manually match missing-payment INV-015 to orphan payment P-010
    manual = client.post(
        "/api/v1/reconcile/manual-match",
        json={
            "invoice_id": "INV-015",
            "payment_id": "P-010",
            "note": "Confirmed deposit belongs to INV-015",
        },
        headers=clerk_h,
    )
    assert manual.status_code == 200
    assert manual.json()["match_type"] == "manual"

    # INV-015 missing_payment and P-010 unknown_reference should now be resolved (INV-001 remains open)
    open_missing = client.get(
        "/api/v1/exceptions?status=open&category=missing_payment",
        headers=viewer_h,
    ).json()
    assert {e["invoice_id"] for e in open_missing} == {"INV-001"}
    open_unknown = client.get(
        "/api/v1/exceptions?status=open&category=unknown_reference",
        headers=viewer_h,
    ).json()
    assert {e["payment_id"] for e in open_unknown} == {"P-032"}

    # Re-running reconciliation preserves the manual match and does not re-open resolved exceptions
    assert client.post("/api/v1/reconcile/run", headers=clerk_h).status_code == 200
    manual_matches = client.get(
        "/api/v1/reconcile/matches?match_type=manual",
        headers=viewer_h,
    ).json()
    assert len(manual_matches) == 1
    assert manual_matches[0]["invoice_id"] == "INV-015"

    # Clerk resolves a reference_format exception and marks invoice matched
    ref_excs = client.get(
        "/api/v1/exceptions?status=open&category=reference_format",
        headers=viewer_h,
    ).json()
    target = ref_excs[0]
    resolved = client.patch(
        f"/api/v1/exceptions/{target['exception_id']}",
        json={
            "status": "resolved",
            "resolution_note": "Verified reference typo with bank memo",
            "mark_invoice_matched": True,
        },
        headers=clerk_h,
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"

    # Re-run does not re-open the clerk-resolved reference_format exception
    assert client.post("/api/v1/reconcile/run", headers=clerk_h).status_code == 200
    still_resolved = client.get(
        f"/api/v1/exceptions/{target['exception_id']}",
        headers=viewer_h,
    ).json()
    assert still_resolved["status"] == "resolved"

    # Export CSV & JSON
    csv_res = client.get("/api/v1/exceptions/export?format=csv&status=open", headers=viewer_h)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    assert "exception_id,category,severity,status" in csv_res.text

    json_res = client.get("/api/v1/exceptions/export?format=json&status=open", headers=viewer_h)
    assert json_res.status_code == 200
    assert isinstance(json_res.json(), list)
