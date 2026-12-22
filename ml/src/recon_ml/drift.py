"""Population stability index (PSI) drift monitoring for ReconFlow ML (Module 28)."""
from __future__ import annotations

import math
from bisect import bisect_left
from typing import Any

EPS = 1e-4
WATCH_THRESHOLD = 0.10
ALERT_THRESHOLD = 0.25


def bin_edges(reference: list[float], bins: int = 10) -> list[float]:
    """Return unique inner quantile cut points from the reference sample."""
    values = sorted(reference)
    cuts = [values[min(len(values) - 1, int(len(values) * i / bins))] for i in range(1, bins)]
    return sorted(set(cuts))


def shares(values: list[float], edges: list[float]) -> list[float]:
    """Compute the fraction of values falling into each bin defined by edges."""
    counts = [0] * (len(edges) + 1)
    for value in values:
        counts[bisect_left(edges, value)] += 1
    return [count / len(values) for count in counts]


def psi(reference: list[float], current: list[float], bins: int = 10) -> float:
    """Compute PSI between reference and current numeric distributions (0.0 if either is empty)."""
    if not reference or not current:
        return 0.0
    edges = bin_edges(reference, bins)
    expected = [max(s, EPS) for s in shares(reference, edges)]
    actual = [max(s, EPS) for s in shares(current, edges)]
    return round(sum((a - e) * math.log(a / e) for a, e in zip(actual, expected)), 4)


def drift_status(value: float, watch: float = WATCH_THRESHOLD, alert: float = ALERT_THRESHOLD) -> str:
    """Classify a PSI value as OK, WATCH, or ALERT."""
    if value < watch:
        return "OK"
    if value < alert:
        return "WATCH"
    return "ALERT"


def summarize_feature_drift(
    reference_rows: list[dict[str, Any]],
    current_rows: list[dict[str, Any]],
    features: list[str],
    bins: int = 10,
) -> dict[str, dict[str, Any]]:
    """Compute PSI, status, and missing/zero diagnostics for each numeric feature."""
    report: dict[str, dict[str, Any]] = {}
    for feature in features:
        ref_vals = [float(r[feature]) for r in reference_rows if r.get(feature) not in (None, "")]
        cur_vals = [float(r[feature]) for r in current_rows if r.get(feature) not in (None, "")]
        value = psi(ref_vals, cur_vals, bins=bins)
        zero_rate = (sum(1 for x in cur_vals if x == 0.0) / len(cur_vals)) if cur_vals else 0.0
        report[feature] = {
            "psi": value,
            "status": drift_status(value),
            "ref_count": len(ref_vals),
            "cur_count": len(cur_vals),
            "ref_mean": round(sum(ref_vals) / len(ref_vals), 2) if ref_vals else None,
            "cur_mean": round(sum(cur_vals) / len(cur_vals), 2) if cur_vals else None,
            "cur_zero_rate": round(zero_rate, 4),
        }
    return report
