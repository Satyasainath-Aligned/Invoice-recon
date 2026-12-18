"""Phase 2 tests: payments CRUD, JSON upload, and quarantine reprocess/discard workflow."""
import json


def test_payments_crud_and_quarantine_reprocess(client, seeded_tokens):
    viewer_h = seeded_tokens["viewer"]
    clerk_h = seeded_tokens["clerk"]

    # Create single payment
    create_res = client.post(
        "/api/v1/payments",
        json={
            "payment_id": "P-100",
            "invoice_ref": "INV-001",
            "payer_name": "Zen Office",
            "amount_paid": 1656.56,
            "paid_on": "2026-12-20",
        },
        headers=clerk_h,
    )
    assert create_res.status_code == 201
    assert create_res.headers["Location"] == "/api/v1/payments/P-100"

    # Duplicate payment -> 409
    dup = client.post(
        "/api/v1/payments",
        json={
            "payment_id": "P-100",
            "invoice_ref": "INV-001",
            "payer_name": "Zen Office",
            "amount_paid": 1656.56,
            "paid_on": "2026-12-20",
        },
        headers=clerk_h,
    )
    assert dup.status_code == 409

    # Upload JSON payment batch with 1 valid row and 2 invalid rows
    batch = [
        {
            "payment_id": "P-101",
            "invoice_ref": "inv 003",
            "payer_name": "Orbit Foods",
            "amount_paid": "461.92",
            "paid_on": "16/11/2026",
        },
        {
            "payment_id": "P-102",
            "invoice_ref": "INV-005",
            "payer_name": "Zen Office",
            "amount_paid": -50,
            "paid_on": "2026-12-20",
        },
        {
            "payment_id": "",
            "invoice_ref": "INV-006",
            "payer_name": "Blue River Ltd",
            "amount_paid": 100,
            "paid_on": "2026-12-20",
        },
    ]
    upload = client.post(
        "/api/v1/payments/upload",
        files={"file": ("bank.json", json.dumps(batch).encode("utf-8"), "application/json")},
        headers=clerk_h,
    )
    assert upload.status_code == 200
    assert upload.json()["accepted_rows"] == 1
    assert upload.json()["quarantined_rows"] == 2

    # List pending quarantine
    q_list = client.get("/api/v1/pipeline/quarantine?status=pending", headers=viewer_h).json()
    assert len(q_list) == 2
    neg_item = next(q for q in q_list if q["raw_payload"]["payment_id"] == "P-102")
    bad_id_item = next(q for q in q_list if q["raw_payload"]["payment_id"] == "")

    # Reprocess P-102 with corrected positive amount
    reprocess = client.post(
        f"/api/v1/pipeline/quarantine/{neg_item['quarantine_id']}/reprocess",
        json={
            "payload": {
                "payment_id": "P-102",
                "invoice_ref": "INV-005",
                "payer_name": "Zen Office",
                "amount_paid": 1075.41,
                "paid_on": "2026-12-20",
            }
        },
        headers=clerk_h,
    )
    assert reprocess.status_code == 200
    assert reprocess.json()["status"] == "reprocessed"

    # Discard the empty-ID quarantine row
    discard = client.post(
        f"/api/v1/pipeline/quarantine/{bad_id_item['quarantine_id']}/discard",
        headers=clerk_h,
    )
    assert discard.status_code == 200
    assert discard.json()["status"] == "discarded"

    # Verify payments ledger now has P-100, P-101, P-102
    listed = client.get("/api/v1/payments?search=P-10", headers=viewer_h)
    assert listed.status_code == 200
    assert listed.json()["total"] == 3
