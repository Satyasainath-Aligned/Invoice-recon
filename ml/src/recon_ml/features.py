"""Shared feature engineering for training and live scoring (Modules 18-19).

Both batch training and real-time API scoring call `add_features()` / `add_features_row()`
so feature definitions never drift between training and serving.
"""
from __future__ import annotations

import math
from collections import defaultdict, deque
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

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
    "line_count",
    "has_po",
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


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value is None:
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def add_features_row(record: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of one invoice record with derived pre-match features.

    Safe for missing optional columns and guards against division by zero.
    """
    out = dict(record)
    if out.get("line_count") is None and out.get("lines") is not None:
        out["line_count"] = out["lines"]
    if out.get("has_po") is None and out.get("po_number") not in (None, ""):
        out["has_po"] = 1
    if out.get("vendor") is None:
        out["vendor"] = "unknown"
    if out.get("origin") is None:
        out["origin"] = "unknown"
    out["vendor"] = str(out["vendor"])
    out["origin"] = str(out["origin"])
    out.setdefault("vendor_recent_exception_rate", None)
    for column in BASE_NUMERIC:
        out[column] = _to_float_or_none(out.get(column))

    if out["amount"] is not None and out["line_count"] is not None and out["line_count"] > 0:
        out["amount_per_line"] = out["amount"] / out["line_count"]
    else:
        out["amount_per_line"] = None

    if out["days_to_due"] is not None:
        out["due_soon"] = 1 if out["days_to_due"] <= 7 else 0
    else:
        out["due_soon"] = None

    return out


def add_features(df):
    """DataFrame wrapper over the exact same feature logic (never mutates input)."""
    import pandas as pd

    if df.empty:
        out = df.copy()
        for column in BASE_NUMERIC + DERIVED_FEATURES:
            if column not in out:
                out[column] = pd.Series(index=out.index, dtype="float64")
        for column in CATEGORICAL:
            if column not in out:
                out[column] = pd.Series(index=out.index, dtype="object")
        return out

    records = [add_features_row(row) for row in df.to_dict(orient="records")]
    out = pd.DataFrame(records, index=df.index)
    for column in BASE_NUMERIC + DERIVED_FEATURES:
        out[column] = pd.to_numeric(out[column], errors="coerce")
    return out


def extract_training_rows(
    engine: Engine,
    target_mode: Literal["any", "high_impact"] = "any",
) -> list[dict[str, Any]]:
    """Read pre-match features and derive the requested exception label from outcomes.

    Outcome tables are used only for the target. Feature values come only from
    invoice receipt-time columns and earlier vendor outcomes.
    """
    if target_mode not in ("any", "high_impact"):
        raise ValueError(f"Unsupported target mode: {target_mode}")
    with engine.connect() as conn:
        raw = conn.execute(
            text(
                """
                SELECT
                    i.invoice_id,
                    v.name AS vendor,
                    i.amount,
                    i.due_date,
                    i.received_on,
                    i.created_at,
                    i.po_number,
                    i.has_po,
                    i.line_count,
                    i.origin,
                    CASE WHEN EXISTS (
                        SELECT 1
                        FROM exceptions e
                        WHERE e.invoice_id = i.invoice_id
                          AND (
                            (:target_mode = 'any' AND e.category != 'reference_format')
                            OR (:target_mode = 'high_impact' AND e.severity = 'high')
                          )
                    ) THEN 1 ELSE 0 END AS became_exception
                FROM invoices i
                JOIN vendors v ON v.vendor_id = i.vendor_id
                ORDER BY i.invoice_id ASC
                """
            ),
            {"target_mode": target_mode},
        ).mappings().all()

    rows: list[dict[str, Any]] = []
    prior_exc: defaultdict[str, int] = defaultdict(int)
    recent_outcomes: defaultdict[str, deque[int]] = defaultdict(lambda: deque(maxlen=ROLLING_WINDOW))
    for rec in raw:
        due_date = _as_date(rec["due_date"])
        received_on = _as_date(rec["received_on"])
        event_date = next(
            (
                parsed
                for parsed in (
                    received_on,
                    _as_date(rec["created_at"]),
                    due_date,
                )
                if parsed is not None
            ),
            None,
        )

        row = {
            "invoice_id": rec["invoice_id"],
            "event_date": event_date.isoformat() if event_date else "9999-12-31",
            "received_on": received_on.isoformat() if received_on else None,
            "vendor": rec["vendor"],
            "origin": rec["origin"] or "unknown",
            "amount": float(rec["amount"]) if rec["amount"] is not None else None,
            "po_number": rec["po_number"],
            "line_count": rec["line_count"],
            "has_po": (
                int(bool(rec["has_po"]))
                if rec["has_po"] is not None
                else (int(bool(str(rec["po_number"]).strip())) if rec["po_number"] is not None else None)
            ),
            "vendor_past_exceptions": 0,
            "vendor_recent_exception_rate": 0.0,
            "days_to_due": (due_date - event_date).days if due_date and event_date else None,
            "became_exception": int(rec["became_exception"]),
        }
        rows.append(row)

    rows.sort(key=lambda row: (row["event_date"], row["invoice_id"]))
    by_event_date: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_event_date[row["event_date"]].append(row)
    for event_date in sorted(by_event_date):
        day_rows = by_event_date[event_date]
        for row in day_rows:
            history = recent_outcomes[row["vendor"]]
            row["vendor_past_exceptions"] = prior_exc[row["vendor"]]
            row["vendor_recent_exception_rate"] = (
                round(sum(history) / len(history), 4) if history else 0.0
            )
        # Do not let same-day outcomes leak into another invoice's pre-match features.
        for row in day_rows:
            recent_outcomes[row["vendor"]].append(row["became_exception"])
            if row["became_exception"] == 1:
                prior_exc[row["vendor"]] += 1
    return rows
