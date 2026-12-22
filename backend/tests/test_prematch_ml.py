from datetime import date
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from app.db.schema import exceptions as exceptions_table
from app.db.schema import invoices as invoices_table
from app.db.schema import vendors as vendors_table
from app.repositories.invoice_repo import InvoiceRepository
from app.services.cleaning_service import clean_invoice_rows
from app.services.contract_service import validate_invoice_batch

from app.core.ml_bridge import ensure_ml_on_path

ensure_ml_on_path()
from recon_ml.features import FEATURE_COLUMNS, add_features, add_features_row, extract_training_rows
from recon_ml.pipeline import dynamic_three_way_split
from recon_ml import train as train_module


def test_invoice_prematch_fields_persist_on_create_update_and_batch(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
    db_engine: Engine,
):
    headers = seeded_tokens["clerk"]
    created = client.post(
        "/api/v1/invoices",
        headers=headers,
        json={
            "invoice_id": "INV-900",
            "vendor": "Pre-Match Vendor",
            "amount": 125.5,
            "due_date": "2026-02-20",
            "received_on": "2026-02-02",
            "po_number": "PO-900",
            "line_count": 3,
            "origin": "domestic",
        },
    )
    assert created.status_code == 201
    assert created.json()["has_po"] is True
    assert created.json()["received_on"] == "2026-02-02"
    assert created.json()["line_count"] == 3

    updated = client.patch(
        "/api/v1/invoices/INV-900",
        headers=headers,
        json={"po_number": None, "origin": "import"},
    )
    assert updated.status_code == 200
    assert updated.json()["has_po"] is False
    assert updated.json()["origin"] == "import"

    older_payload = {
        "invoice_id": "INV-901",
        "vendor": "Legacy Payload Vendor",
        "amount": 50,
        "due_date": "2026-02-20",
        "status": "open",
    }
    cleaned = clean_invoice_rows([older_payload])
    accepted, quarantined, errors = validate_invoice_batch(cleaned)
    assert errors == []
    assert quarantined == []
    assert accepted[0]["received_on"] is None
    assert accepted[0]["has_po"] is None
    assert InvoiceRepository(db_engine).upsert_many(accepted) == 1
    assert InvoiceRepository(db_engine).get("INV-901")["origin"] is None

    batch = clean_invoice_rows(
        [
            {
                "invoice_id": "INV-902",
                "vendor": "Batch Metadata Vendor",
                "amount": 80,
                "due_date": "2026-02-21",
                "received_on": "2026-02-03",
                "po_number": "PO-902",
                "line_count": 2,
                "origin": "nyc_hpd",
            }
        ]
    )
    batch_rows, batch_quarantine, _ = validate_invoice_batch(batch)
    assert batch_quarantine == []
    assert InvoiceRepository(db_engine).upsert_many(batch_rows) == 1
    stored = InvoiceRepository(db_engine).get("INV-902")
    assert stored["po_number"] == "PO-902"
    assert stored["has_po"] is True
    assert stored["line_count"] == 2
    assert stored["origin"] == "nyc_hpd"
    status = client.get("/api/v1/invoices/score/status", headers=seeded_tokens["viewer"])
    assert status.status_code == 200
    assert status.json()["target_mode"] is None
    assert status.json()["evaluation_summary"] is None


def test_training_rows_use_prematch_metadata_and_high_impact_target(db_engine: Engine):
    with db_engine.begin() as conn:
        vendor_id = conn.execute(
            vendors_table.insert().values(name="Feature Vendor")
        ).inserted_primary_key[0]
        invoices = [
            {
                "invoice_id": "INV-910",
                "vendor_id": vendor_id,
                "amount": 100,
                "due_date": date(2026, 2, 15),
                "received_on": date(2026, 2, 1),
                "po_number": "PO-910",
                "has_po": None,
                "line_count": 2,
                "origin": "nyc_hpd",
                "status": "exception",
                "notes": "outcome detail must not be a feature",
            },
            {
                "invoice_id": "INV-911",
                "vendor_id": vendor_id,
                "amount": 200,
                "due_date": date(2026, 2, 16),
                "received_on": date(2026, 2, 2),
                "notes": None,
                "po_number": None,
                "has_po": None,
                "line_count": None,
                "origin": None,
                "status": "exception",
            },
            {
                "invoice_id": "INV-912",
                "vendor_id": vendor_id,
                "amount": 300,
                "due_date": date(2026, 2, 17),
                "received_on": date(2026, 2, 3),
                "notes": None,
                "po_number": None,
                "has_po": None,
                "line_count": None,
                "origin": None,
                "status": "exception",
            },
        ]
        conn.execute(invoices_table.insert(), invoices)
        conn.execute(
            exceptions_table.insert(),
            [
                {
                    "category": "value_mismatch",
                    "severity": "high",
                    "status": "open",
                    "invoice_id": "INV-910",
                    "detail": "high impact label",
                },
                {
                    "category": "missing_payment",
                    "severity": "medium",
                    "status": "open",
                    "invoice_id": "INV-911",
                    "detail": "medium impact label",
                },
                {
                    "category": "reference_format",
                    "severity": "low",
                    "status": "open",
                    "invoice_id": "INV-912",
                    "detail": "ignored label",
                },
            ],
        )

    rows = extract_training_rows(db_engine)
    high_impact_rows = extract_training_rows(db_engine, target_mode="high_impact")
    by_id = {row["invoice_id"]: row for row in rows}
    high_by_id = {row["invoice_id"]: row for row in high_impact_rows}

    assert by_id["INV-910"]["received_on"] == "2026-02-01"
    assert by_id["INV-910"]["event_date"] == "2026-02-01"
    assert by_id["INV-910"]["days_to_due"] == 14
    assert by_id["INV-910"]["has_po"] == 1
    assert by_id["INV-910"]["line_count"] == 2
    assert by_id["INV-910"]["origin"] == "nyc_hpd"
    assert [by_id[key]["became_exception"] for key in ("INV-910", "INV-911", "INV-912")] == [1, 1, 0]
    assert [high_by_id[key]["became_exception"] for key in ("INV-910", "INV-911", "INV-912")] == [1, 0, 0]
    assert not {
        "status",
        "notes",
        "updated_at",
        "exceptions",
        "payments",
        "reconciliation_matches",
    }.intersection(by_id["INV-910"])
    assert not set(FEATURE_COLUMNS).intersection(
        {
            "status",
            "notes",
            "updated_at",
            "vendor_past_exceptions",
            "vendor_recent_exception_rate",
        }
    )

    row_features = add_features_row(by_id["INV-910"])
    pd = pytest.importorskip("pandas")
    frame_features = add_features(pd.DataFrame([by_id["INV-910"]])).iloc[0]
    for column in FEATURE_COLUMNS:
        assert row_features[column] == frame_features[column]


def test_chronological_split_keeps_each_event_date_in_one_partition():
    pd = pytest.importorskip("pandas")
    rows = [
        {
            "event_date": f"2026-03-{day:02d}",
            "became_exception": int(day % 2 == 0),
            "vendor": "Split Vendor",
            "amount": 100,
            "origin": "domestic",
        }
        for day in range(1, 7)
        for _ in range(2)
    ]

    train, valid, holdout, cutoffs = dynamic_three_way_split(
        pd.DataFrame(rows), train_frac=0.5, valid_frac=0.25
    )
    train_dates = set(train["event_date"])
    valid_dates = set(valid["event_date"])
    holdout_dates = set(holdout["event_date"])

    assert train_dates.isdisjoint(valid_dates)
    assert train_dates.isdisjoint(holdout_dates)
    assert valid_dates.isdisjoint(holdout_dates)
    assert max(train_dates) < min(valid_dates) < min(holdout_dates)
    assert cutoffs["valid_from"] == min(valid_dates)
    assert cutoffs["holdout_from"] == min(holdout_dates)


def test_promoted_training_writes_full_evaluation_report(monkeypatch, tmp_path):
    pytest.importorskip("pandas")
    pytest.importorskip("joblib")
    import pandas as pd

    extracted_target_modes: list[str] = []
    monkeypatch.setattr(train_module, "_get_engine", lambda _url: create_engine("sqlite://"))

    def fake_extract(_engine, *, target_mode):
        extracted_target_modes.append(target_mode)
        return [{"became_exception": int(index < 25)} for index in range(200)]

    monkeypatch.setattr(train_module, "extract_training_rows", fake_extract)
    train_rows = pd.DataFrame({"event_date": ["2026-01-01"], "became_exception": [0]})
    valid_rows = pd.DataFrame(
        {"event_date": ["2026-02-01"], "became_exception": [1], "has_po": [1]}
    )
    holdout_rows = pd.DataFrame(
        {"event_date": ["2026-03-01"], "became_exception": [1], "has_po": [1]}
    )
    monkeypatch.setattr(
        train_module,
        "dynamic_three_way_split",
        lambda _df: (train_rows, valid_rows, holdout_rows, {
            "valid_from": "2026-02-01",
            "holdout_from": "2026-03-01",
        }),
    )
    board = pd.DataFrame(
        [{"model": "random_forest", "avg_precision": 0.8, "recall": 1.0, "precision": 0.5}]
    )
    fitted = {
        "random_forest": SimpleNamespace(
            named_steps={"model": SimpleNamespace(get_params=lambda: {})}
        )
    }
    monkeypatch.setattr(train_module, "leaderboard", lambda *_args, **_kwargs: (board, fitted))
    monkeypatch.setattr(train_module, "_maybe_log_mlflow", lambda *_args, **_kwargs: None)
    evaluation = {
        "cv": {"folds": [{"fold": 1, "avg_precision": 0.7}], "mean": 0.7, "std": 0.0},
        "holdout": {
            "rows": 1,
            "positives": 1,
            "model": {"avg_precision": 0.8, "precision": 0.5, "recall": 1.0},
            "rule": {"avg_precision": 0.5, "precision": 1.0, "recall": 1.0},
        },
        "brier": 0.1,
        "calibration": [{"band": "(0.8, 1.0]", "rows": 1, "predicted": 0.9, "actual": 1.0}],
        "calibrated": False,
        "score_warning": "Uncalibrated ranking.",
        "impact": [["amount", 0.2]],
        "fairness": {"by_vendor": {"model": {"Vendor A": 1.0}}, "by_origin": {"model": {"domestic": 1.0}}},
    }
    monkeypatch.setattr(train_module, "evaluate_holdout", lambda *_args, **_kwargs: ({"fake": True}, evaluation))
    monkeypatch.setattr(train_module, "passes_promotion_gate", lambda _report: (True, []))

    result = train_module.train_and_promote(
        models_dir=tmp_path / "models", target_mode="high_impact"
    )
    saved_report = json.loads((tmp_path / "models" / "evaluation.json").read_text(encoding="utf-8"))

    assert extracted_target_modes == ["high_impact"]
    assert result["promoted"] is True
    assert saved_report["gate"]["verdict"] == "PROMOTED"
    assert saved_report["evaluation"]["cv"]["folds"][0]["avg_precision"] == 0.7
    assert saved_report["evaluation"]["holdout"]["model"]["avg_precision"] == 0.8
    assert saved_report["evaluation"]["calibration"]
    assert saved_report["evaluation"]["fairness"]["by_origin"]["model"]["domestic"] == 1.0
    assert saved_report["evaluation"]["impact"] == [["amount", 0.2]]
    assert saved_report["card"]["target_mode"] == "high_impact"
