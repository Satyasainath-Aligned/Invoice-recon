"""Read-only data-reasoning report for Invoice & Payment Reconciliation (Module 17 pattern).

Inspects the local SQLite database without modifying any tables or rows:
- Label balance (`became_exception`, derived from `exceptions` linked to each invoice)
- Chronological time split (no random shuffling)
- Leak audit (`status`, `notes_present`, and post-outcome flags vs pre-match features)
- Majority and simple rule baselines (accuracy, precision, recall)
- Recall sliced by vendor (showing `n/a` when a vendor has no positive rows in the test split)

Run from `invoice-reconciliation-app/ml`:
    python scripts/reasoning_report.py
    python scripts/reasoning_report.py --db ../database/db/dev.db
"""
from __future__ import annotations

import argparse
import sqlite3
from collections import Counter, defaultdict, deque
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "database" / "db" / "dev.db"
ROLLING_WINDOW = 20
BASELINE_RATE_THRESHOLD = 0.25

PRE_MATCH_FEATURES = ["vendor", "amount", "received_on", "has_po", "line_count", "origin"]
LEAK_AUDIT_COLS = ["status", "has_notes", "has_match_row"]


def load_rows(db_path: Path, target_mode: str = "any") -> list[dict]:
    """Load invoices with vendor names and post-outcome flags (read-only).

    Excludes low-severity `reference_format` notices from `became_exception` so the
    target label tracks actionable payment/reconciliation exceptions.
    """
    if target_mode not in {"any", "high_impact"}:
        raise ValueError(f"Unsupported target mode: {target_mode}")
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        raw = conn.execute(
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
                i.status,
                CASE WHEN i.notes IS NOT NULL AND TRIM(i.notes) != '' THEN 1 ELSE 0 END AS has_notes,
                CASE WHEN EXISTS (
                    SELECT 1
                    FROM exceptions e
                    WHERE e.invoice_id = i.invoice_id
                      AND (
                        (:target_mode = 'any' AND e.category != 'reference_format')
                        OR (:target_mode = 'high_impact' AND e.severity = 'high')
                      )
                ) THEN 1 ELSE 0 END AS became_exception,
                CASE WHEN EXISTS (
                    SELECT 1 FROM reconciliation_matches m WHERE m.invoice_id = i.invoice_id
                ) THEN 1 ELSE 0 END AS has_match_row
            FROM invoices i
            JOIN vendors v ON v.vendor_id = i.vendor_id
            ORDER BY i.invoice_id ASC
            """,
            {"target_mode": target_mode},
        ).fetchall()
    finally:
        conn.close()

    rows: list[dict] = []
    recent_outcomes: defaultdict[str, deque[int]] = defaultdict(lambda: deque(maxlen=ROLLING_WINDOW))
    for r in raw:
        row = dict(r)
        row["event_date"] = (
            row["received_on"] or str(row["created_at"] or "")[:10] or row["due_date"]
        )
        row["origin"] = row["origin"] or None
        row["received_on"] = row["received_on"] or None
        rows.append(row)

    rows.sort(key=lambda row: (row["event_date"], row["invoice_id"]))
    by_event_date: defaultdict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_event_date[row["event_date"]].append(row)
    for event_date in sorted(by_event_date):
        day_rows = by_event_date[event_date]
        for row in day_rows:
            history = recent_outcomes[row["vendor"]]
            row["vendor_recent_exception_rate"] = round(
                (sum(history) / len(history)) if history else 0.0, 4
            )
        for row in day_rows:
            history = recent_outcomes[row["vendor"]]
            history.append(row["became_exception"])
    return rows


def time_split(rows: list[dict], train_fraction: float = 0.75) -> tuple[list[dict], list[dict], str]:
    """Split chronologically by pre-match event date, keeping cutoff dates together."""
    dates = sorted({r["event_date"] for r in rows})
    if len(dates) < 2:
        return rows, [], dates[0] if dates else "n/a"
    target_idx = max(1, min(len(dates) - 1, int(len(dates) * train_fraction)))
    cutoff = dates[target_idx]
    train = [r for r in rows if r["event_date"] < cutoff]
    test = [r for r in rows if r["event_date"] >= cutoff]
    return train, test, cutoff


def scores(y_true: list[int], y_pred: list[int]) -> dict:
    """Binary classification metrics for label 1 (zero-denominator safe)."""
    tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)
    tn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)
    total = tp + fp + fn + tn
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "accuracy": round((tp + tn) / total, 3) if total else 0.0,
        "precision": round(tp / (tp + fp), 3) if (tp + fp) else 0.0,
        "recall": round(tp / (tp + fn), 3) if (tp + fn) else 0.0,
    }


def leak_suspects(rows: list[dict], cols: list[str], min_lift: float = 0.05) -> list[tuple[str, float]]:
    """Columns whose best single-column rule beats the majority baseline by >= min_lift."""
    if not rows:
        return []
    labels = [r["became_exception"] for r in rows]
    rate = sum(labels) / len(labels)
    majority = max(rate, 1.0 - rate)
    suspects: list[tuple[str, float]] = []

    for col in cols:
        values = [r[col] for r in rows]
        best = majority
        if all(isinstance(v, (int, float)) for v in values):
            unique_vals = sorted(set(values))
            for cut in unique_vals:
                for pred in (
                    [1 if v >= cut else 0 for v in values],
                    [1 if v < cut else 0 for v in values],
                ):
                    acc = sum(1 for p, y in zip(pred, labels) if p == y) / len(labels)
                    best = max(best, acc)
        else:
            for val in set(values):
                pred = [1 if v == val else 0 for v in values]
                acc = sum(1 for p, y in zip(pred, labels) if p == y) / len(labels)
                best = max(best, acc)
        if best - majority >= min_lift:
            suspects.append((col, round(best, 3)))
    return suspects


def quantile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return float(s[idx])


def recall_by_vendor(test: list[dict], y_pred: list[int]) -> dict[str, float | str]:
    groups: defaultdict[str, tuple[list[int], list[int]]] = defaultdict(lambda: ([], []))
    for row, pred in zip(test, y_pred):
        yt, yp = groups[row["vendor"]]
        yt.append(row["became_exception"])
        yp.append(pred)
    out: dict[str, float | str] = {}
    for vendor in sorted(groups):
        yt, yp = groups[vendor]
        if sum(yt) == 0:
            out[vendor] = "n/a (0 positives)"
        else:
            out[vendor] = scores(yt, yp)["recall"]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only pre-match data-reasoning report.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Path to SQLite database file.")
    parser.add_argument("--target", choices=("any", "high_impact"), default="any")
    args = parser.parse_args()

    rows = load_rows(args.db, target_mode=args.target)
    total = len(rows)
    if total == 0:
        print(f"No invoices found in {args.db}.")
        return

    positives = sum(r["became_exception"] for r in rows)
    rate = positives / total
    status_mismatch = sum(
        1 for r in rows if (r["status"] == "exception") != (r["became_exception"] == 1)
    )

    print(f"Database: {args.db}")
    print(f"Target:   {args.target}")
    print(f"History:  {total} invoices | became_exception = 1: {positives} ({rate:.1%})")
    print(f"Status vs exceptions table mismatch: {status_mismatch} row(s)")

    print("\nPre-match metadata missingness:")
    for column in ("has_po", "line_count", "origin", "received_on"):
        missing = sum(1 for row in rows if row.get(column) is None or row.get(column) == "")
        print(f"  - {column}: {missing}/{total} ({missing / total:.1%})")

    train, test, cutoff = time_split(rows)
    train_pos = sum(r["became_exception"] for r in train)
    test_pos = sum(r["became_exception"] for r in test)
    print(
        f"Split:    {len(train)} train (event_date < {cutoff}, {train_pos} pos) | "
        f"{len(test)} test (event_date >= {cutoff}, {test_pos} pos)"
    )

    if total < 200 or test_pos < 20:
        print(
            "Warning:  Too few rows/positives to trust any ML model yet; "
            "treat metrics below as schema/baseline sanity checks only."
        )

    suspects = leak_suspects(rows, PRE_MATCH_FEATURES + LEAK_AUDIT_COLS)
    print(f"\nLeak suspects (single-column accuracy >= majority + 0.05): {suspects or 'none'}")

    if not test:
        print("\nNot enough distinct dates for a test split.")
        return

    y_test = [r["became_exception"] for r in test]
    majority_label = Counter(r["became_exception"] for r in train).most_common(1)[0][0]
    p75_amount = quantile([float(r["amount"]) for r in train], 0.75)

    baselines = [
        ("majority (always mode)", [majority_label] * len(test)),
        (f"rule: amount >= {p75_amount:.2f}", [1 if r["amount"] >= p75_amount else 0 for r in test]),
        (
            f"rule: rolling exc rate >= {BASELINE_RATE_THRESHOLD:.2f}",
            [1 if r["vendor_recent_exception_rate"] >= BASELINE_RATE_THRESHOLD else 0 for r in test],
        ),
    ]

    print("\nbaseline                        tp  fp  fn  tn  accuracy  precision  recall")
    for name, pred in baselines:
        s = scores(y_test, pred)
        print(
            f"{name:<32}{s['tp']:>2}{s['fp']:>4}{s['fn']:>4}{s['tn']:>4}"
            f"{s['accuracy']:>10}{s['precision']:>11}{s['recall']:>8}"
        )

    print("\nRecall by vendor (rolling vendor exc rate rule):")
    for vendor, val in recall_by_vendor(test, baselines[2][1]).items():
        print(f"  - {vendor}: {val}")


if __name__ == "__main__":
    main()
