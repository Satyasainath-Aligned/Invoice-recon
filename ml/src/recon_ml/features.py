"""Shared feature engineering for training and live scoring (Modules 18-19).

Both batch training and real-time API scoring call `add_features()` / `add_features_row()`
so feature definitions never drift between training and serving.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

APP_ROOT = Path(__file__).resolve().parents[3]
ML_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = APP_ROOT / "database" / "db" / "dev.db"
DEFAULT_MODELS_DIR = ML_ROOT / "models"

ROLLING_WINDOW = 20
# Exclude harmless bank-reference formatting notices (`reference_format`) from the ML target label.
IGNORED_EXCEPTION_CATEGORIES = ("reference_format",)

BASE_NUMERIC = [
    "amount",
    "lines",
    "has_po",
    "vendor_past_exceptions",
    "vendor_recent_exception_rate",
    "days_to_due",
]
DERIVED_FEATURES = ["amount_per_line", "due_soon"]
CATEGORICAL = ["vendor", "origin"]
NUMERIC = BASE_NUMERIC + DERIVED_FEATURES
FEATURE_COLUMNS = NUMERIC + CATEGORICAL


def _to_float_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def add_features_row(record: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of one invoice record with derived pre-match features.

    Safe for missing optional columns (`lines`, `has_po`, `origin`, `days_to_due`)
    and guards against division by zero (`lines == 0` -> `None`, never `inf`).
    """
    out = dict(record)
    amount = _to_float_or_none(out.get("amount"))
    lines = _to_float_or_none(out.get("lines"))
    days_to_due = _to_float_or_none(out.get("days_to_due"))

    if amount is not None and lines is not None and lines > 0:
        out["amount_per_line"] = amount / lines
    else:
        out["amount_per_line"] = None

    if days_to_due is not None:
        out["due_soon"] = 1 if days_to_due <= 7 else 0
    else:
        out["due_soon"] = None

    out.setdefault("vendor", "unknown")
    out.setdefault("origin", "unknown")
    out.setdefault("vendor_recent_exception_rate", None)
    return out


def add_features(df):
    """DataFrame wrapper over the exact same feature logic (never mutates input)."""
    import pandas as pd

    out = df.copy()
    for col in BASE_NUMERIC:
        if col not in out.columns:
            out[col] = float("nan")
    for col in CATEGORICAL:
        if col not in out.columns:
            out[col] = "unknown"

    lines = pd.to_numeric(out["lines"], errors="coerce")
    amount = pd.to_numeric(out["amount"], errors="coerce")
    days_to_due = pd.to_numeric(out["days_to_due"], errors="coerce")

    amount = amount.replace([float("inf"), float("-inf")], float("nan"))
    lines = lines.replace([float("inf"), float("-inf")], float("nan"))
    days_to_due = days_to_due.replace([float("inf"), float("-inf")], float("nan"))

    out["amount_per_line"] = amount.where(lines > 0).div(lines.where(lines > 0))
    out["due_soon"] = days_to_due.le(7).astype(float).where(days_to_due.notna())
    out["vendor"] = out["vendor"].fillna("unknown").astype(str)
    out["origin"] = out["origin"].fillna("unknown").astype(str)
    return out


def extract_training_rows(engine: Engine) -> list[dict[str, Any]]:
    """Read labeled pre-match rows from the app database with point-in-time history.

    Excludes post-outcome leaks (`invoices.status`, `invoices.updated_at`, `notes`,
    `exceptions.*`, `reconciliation_matches.*`, `payments.*`).
    """
    with engine.connect() as conn:
        raw = conn.execute(
            text(
                """
                SELECT
                    i.invoice_id,
                    v.name AS vendor,
                    i.amount,
                    i.due_date,
                    i.created_at,
                    CASE WHEN EXISTS (
                        SELECT 1
                        FROM exceptions e
                        WHERE e.invoice_id = i.invoice_id
                          AND e.category != 'reference_format'
                    ) THEN 1 ELSE 0 END AS became_exception
                FROM invoices i
                JOIN vendors v ON v.vendor_id = i.vendor_id
                ORDER BY i.due_date ASC, i.invoice_id ASC
                """
            )
        ).mappings().all()

    rows: list[dict[str, Any]] = []
    prior_exc: defaultdict[str, int] = defaultdict(int)
    recent_outcomes: defaultdict[str, deque[int]] = defaultdict(lambda: deque(maxlen=ROLLING_WINDOW))
    for rec in raw:
        due = rec["due_date"]
        created = rec["created_at"]
        due_str = due.isoformat() if isinstance(due, date) else str(due)[:10]
        created_str = str(created)[:10] if created is not None else due_str
        try:
            days_to_due = (date.fromisoformat(due_str) - date.fromisoformat(created_str)).days
        except ValueError:
            days_to_due = None

        history = recent_outcomes[rec["vendor"]]
        recent_rate = (sum(history) / len(history)) if history else 0.0

        row = {
            "invoice_id": rec["invoice_id"],
            "event_date": due_str,
            "vendor": rec["vendor"],
            "origin": "unknown",
            "amount": float(rec["amount"]),
            "lines": None,
            "has_po": None,
            "vendor_past_exceptions": prior_exc[rec["vendor"]],
            "vendor_recent_exception_rate": round(recent_rate, 4),
            "days_to_due": days_to_due,
            "became_exception": int(rec["became_exception"]),
        }
        rows.append(row)
        # Strictly point-in-time: update vendor history only AFTER recording this invoice.
        history.append(row["became_exception"])
        if row["became_exception"] == 1:
            prior_exc[rec["vendor"]] += 1
    return rows
