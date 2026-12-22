"""Data normalization and deduplication rules adapted from Module 9."""
import re
from datetime import datetime
from typing import Any

CURRENCY_RE = re.compile(r"[₹$€£,\s]")
MULTI_SPACE_RE = re.compile(r"\s+")


def clean_text(value: Any) -> str:
    """Trim outer whitespace and collapse repeated internal spaces."""
    if value is None:
        return ""
    return MULTI_SPACE_RE.sub(" ", str(value).strip())


def clean_amount(value: Any) -> Any:
    """Strip currency symbols and commas; return float when parseable, else raw string."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    cleaned = CURRENCY_RE.sub("", raw)
    try:
        return float(cleaned)
    except ValueError:
        return raw


def clean_date(value: Any) -> Any:
    """Normalize YYYY-MM-DD and DD/MM/YYYY date strings to ISO YYYY-MM-DD."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return raw


def clean_optional_bool(value: Any) -> Any:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return value
    if value in (0, 0.0):
        return False
    if value in (1, 1.0):
        return True
    normalized = clean_text(value).lower()
    if normalized in {"0", "false", "no", "n"}:
        return False
    if normalized in {"1", "true", "yes", "y"}:
        return True
    return value


def deduplicate_latest(rows: list[dict[str, Any]], key_field: str) -> list[dict[str, Any]]:
    """Keep the newest record per non-empty key when exported_at or updated_at is present."""
    ts_field = None
    for candidate in ("updated_at", "exported_at"):
        if any(candidate in r and str(r.get(candidate) or "").strip() for r in rows):
            ts_field = candidate
            break
    if ts_field is None:
        return rows

    by_key: dict[str, tuple[str, dict[str, Any]]] = {}
    passthrough: list[dict[str, Any]] = []
    for row in rows:
        key = clean_text(row.get(key_field))
        if not key:
            passthrough.append(row)
            continue
        ts = str(row.get(ts_field) or "")
        prev = by_key.get(key)
        if prev is None or ts >= prev[0]:
            by_key[key] = (ts, row)
    return [pair[1] for pair in by_key.values()] + passthrough


def clean_invoice_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize raw invoice rows prior to contract validation."""
    deduped = deduplicate_latest(rows, "invoice_id")
    cleaned: list[dict[str, Any]] = []
    for row in deduped:
        status_raw = clean_text(row.get("status"))
        cleaned.append(
            {
                "invoice_id": clean_text(row.get("invoice_id")),
                "vendor": clean_text(row.get("vendor")),
                "amount": clean_amount(row.get("amount")),
                "due_date": clean_date(row.get("due_date")),
                "status": status_raw.lower() if status_raw else "open",
                "notes": clean_text(row.get("notes")) or None,
                "received_on": clean_date(row.get("received_on")),
                "po_number": clean_text(row.get("po_number")) or None,
                "has_po": clean_optional_bool(row.get("has_po")),
                "line_count": row.get("line_count"),
                "origin": clean_text(row.get("origin")) or None,
            }
        )
    return cleaned


def clean_payment_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Normalize raw bank payment rows while preserving raw invoice_ref for reconciliation."""
    deduped = deduplicate_latest(rows, "payment_id")
    cleaned: list[dict[str, Any]] = []
    for row in deduped:
        cleaned.append(
            {
                "payment_id": clean_text(row.get("payment_id")),
                "invoice_ref": str(row.get("invoice_ref") or "").strip(),
                "payer_name": clean_text(row.get("payer_name")),
                "amount_paid": clean_amount(row.get("amount_paid")),
                "paid_on": clean_date(row.get("paid_on")),
                "source_file": clean_text(row.get("source_file")) or None,
            }
        )
    return cleaned
