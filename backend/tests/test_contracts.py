"""Phase 2 tests: cleaning rules, data contracts, quarantine, and sample CSV datasets."""
from pathlib import Path

from app.services.cleaning_service import clean_invoice_rows
from app.services.contract_service import validate_invoice_batch

SAMPLES_DIR = Path(__file__).resolve().parents[1] / "data" / "samples"
TRAINING_ROOT = Path(__file__).resolve().parents[3] / "zero_to_production"


def test_cleaning_handles_currency_dates_spaces_and_dedup():
    raw_rows = [
        {
            "invoice_id": " INV-026 ",
            "vendor": " Acme  Supplies ",
            "amount": "₹1,969.26",
            "due_date": "28/12/2026",
            "status": "MATCHED",
            "exported_at": "2026-12-14T09:55:00",
        },
        {
            "invoice_id": " INV-026 ",
            "vendor": "Acme Supplies",
            "amount": "1979.26",
            "due_date": "28/12/2026",
            "status": "open",
            "exported_at": "2026-12-13T18:00:00",
        },
        {
            "invoice_id": "INV-031",
            "vendor": "Zen Office",
            "amount": "abc",
            "due_date": "2026-12-20",
            "status": "open",
            "exported_at": "2026-12-14T17:00:00",
        },
    ]

    cleaned = clean_invoice_rows(raw_rows)
    assert len(cleaned) == 2

    accepted, quarantined, table_errors = validate_invoice_batch(cleaned)
    assert table_errors == []
    assert len(accepted) == 1
    assert accepted[0]["invoice_id"] == "INV-026"
    assert accepted[0]["vendor"] == "Acme Supplies"
    assert accepted[0]["amount"] == 1969.26
    assert str(accepted[0]["due_date"]) == "2026-12-28"
    assert accepted[0]["status"] == "matched"

    assert len(quarantined) == 1
    assert quarantined[0]["raw_payload"]["invoice_id"] == "INV-031"
    assert "amount" in quarantined[0]["errors"]


def test_contract_quarantines_bad_rows_from_module10_batch(client, seeded_tokens):
    batch_csv = (
        TRAINING_ROOT
        / "module10-lab-kit"
        / "day5-contract"
        / "invoice"
        / "solution"
        / "data"
        / "raw"
        / "invoices_batch_2026-12-15.csv"
    )
    if not batch_csv.exists():
        # Fallback synthetic batch if module directory is absent
        payload = (
            "invoice_id,vendor,amount,due_date,status\n"
            "INV-001,Zen Office,100.00,2026-12-20,open\n"
            "INV_031,Zen Office,100,2026-12-20,open\n"
            "INV-037,Zen Office,-20,2026-12-20,open\n"
        ).encode("utf-8")
        expected_good, expected_bad = 1, 2
    else:
        payload = batch_csv.read_bytes()
        expected_good, expected_bad = 32, 8

    res = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("batch.csv", payload, "text/csv")},
        headers=seeded_tokens["clerk"],
    )
    assert res.status_code == 200
    body = res.json()
    assert body["accepted_rows"] == expected_good
    assert body["quarantined_rows"] == expected_bad
    assert body["upserted_rows"] == expected_good

    q_res = client.get(
        "/api/v1/pipeline/quarantine?status=pending&source_type=invoice",
        headers=seeded_tokens["viewer"],
    )
    assert q_res.status_code == 200
    assert len(q_res.json()) == expected_bad


def test_sample_csv_datasets_ingest_cleanly_and_idempotently(client, seeded_tokens):
    inv_bytes = (SAMPLES_DIR / "sample_invoices.csv").read_bytes()
    pay_bytes = (SAMPLES_DIR / "sample_bank_payments.csv").read_bytes()

    r1 = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("sample_invoices.csv", inv_bytes, "text/csv")},
        headers=seeded_tokens["clerk"],
    )
    assert r1.status_code == 200
    assert r1.json()["upserted_rows"] == 30
    assert r1.json()["quarantined_rows"] == 0

    # Uploading again is idempotent (still 30 invoices total)
    r2 = client.post(
        "/api/v1/invoices/upload",
        files={"file": ("sample_invoices.csv", inv_bytes, "text/csv")},
        headers=seeded_tokens["clerk"],
    )
    assert r2.status_code == 200

    p1 = client.post(
        "/api/v1/payments/upload",
        files={"file": ("sample_bank_payments.csv", pay_bytes, "text/csv")},
        headers=seeded_tokens["clerk"],
    )
    assert p1.status_code == 200
    assert p1.json()["upserted_rows"] == 32
    assert p1.json()["quarantined_rows"] == 0

    status_res = client.get("/api/v1/pipeline/status", headers=seeded_tokens["viewer"])
    assert status_res.status_code == 200
    assert status_res.json()["invoices_count"] == 30
    assert status_res.json()["payments_count"] == 32
    assert status_res.json()["vendors_count"] == 6
