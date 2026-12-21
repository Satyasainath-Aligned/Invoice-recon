"""Chronological splitting, preprocessing + model pipeline, and leaderboard (Module 18)."""
from __future__ import annotations

from typing import Any

from recon_ml.features import CATEGORICAL, FEATURE_COLUMNS, NUMERIC, add_features

LABEL = "became_exception"
DATE_COL = "event_date"


def scores(y_true, y_pred) -> dict[str, Any]:
    """Binary classification counts and zero-denominator-safe metrics for label 1."""
    tp = int(((y_true == 1) & (y_pred == 1)).sum())
    fp = int(((y_true == 0) & (y_pred == 1)).sum())
    fn = int(((y_true == 1) & (y_pred == 0)).sum())
    tn = int(((y_true == 0) & (y_pred == 0)).sum())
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


def rule_baseline(df, rate_threshold: float = 0.25):
    """Deterministic fallback rule: missing PO when available, else rolling vendor exception rate."""
    import pandas as pd

    if "has_po" in df.columns and df["has_po"].notna().any():
        return (df["has_po"] == 0).astype(int)
    if "vendor_recent_exception_rate" in df.columns and df["vendor_recent_exception_rate"].notna().any():
        return (
            pd.to_numeric(df["vendor_recent_exception_rate"], errors="coerce").fillna(0.0)
            >= rate_threshold
        ).astype(int)
    return pd.Series(0, index=df.index)


def dynamic_three_way_split(
    df,
    date_col: str = DATE_COL,
    train_frac: float = 0.55,
    valid_frac: float = 0.20,
):
    """Split chronologically by date quantiles so new arriving data automatically shifts cutoffs."""
    ordered = df.sort_values(date_col, kind="stable").reset_index(drop=True)
    n = len(ordered)
    if n < 10:
        raise ValueError(f"Need at least 10 rows for a 3-way split, got {n}.")

    valid_idx = max(1, min(n - 2, int(n * train_frac)))
    holdout_idx = max(valid_idx + 1, min(n - 1, int(n * (train_frac + valid_frac))))
    valid_from = str(ordered.loc[valid_idx, date_col])
    holdout_from = str(ordered.loc[holdout_idx, date_col])

    train = ordered[ordered[date_col] < valid_from]
    valid = ordered[(ordered[date_col] >= valid_from) & (ordered[date_col] < holdout_from)]
    holdout = ordered[ordered[date_col] >= holdout_from]

    if train.empty or valid.empty or holdout.empty:
        train = ordered.iloc[:valid_idx]
        valid = ordered.iloc[valid_idx:holdout_idx]
        holdout = ordered.iloc[holdout_idx:]
        valid_from = str(valid.iloc[0][date_col])
        holdout_from = str(holdout.iloc[0][date_col])

    return (
        add_features(train),
        add_features(valid),
        add_features(holdout),
        {"valid_from": valid_from, "holdout_from": holdout_from},
    )


def candidates() -> dict[str, Any]:
    """Model candidates from simplest baseline to flexible ensemble (fixed seeds)."""
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.tree import DecisionTreeClassifier

    return {
        "always_majority": DummyClassifier(strategy="most_frequent"),
        "logistic_regression": LogisticRegression(class_weight="balanced", max_iter=1000),
        "decision_tree": DecisionTreeClassifier(max_depth=4, class_weight="balanced", random_state=0),
        "random_forest": RandomForestClassifier(
            n_estimators=200, min_samples_leaf=5, class_weight="balanced", random_state=0
        ),
    }


def build_pipeline(model):
    """Preprocessing + model in one artifact (unseen vendors/origins safely ignored)."""
    from sklearn.compose import ColumnTransformer
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler

    prep = ColumnTransformer(
        [
            (
                "num",
                Pipeline([("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]),
                NUMERIC,
            ),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ]
    )
    return Pipeline([("prep", prep), ("model", model)])


def evaluate(pipeline, rows, threshold: float = 0.5) -> dict[str, float]:
    import pandas as pd
    from sklearn.metrics import average_precision_score

    proba = pipeline.predict_proba(rows[FEATURE_COLUMNS])[:, 1]
    at_t = scores(rows[LABEL], pd.Series((proba >= threshold).astype(int), index=rows.index))
    ap = float(average_precision_score(rows[LABEL], proba)) if rows[LABEL].nunique() > 1 else 0.0
    return {
        "avg_precision": round(ap, 3),
        "recall": at_t["recall"],
        "precision": at_t["precision"],
    }


def leaderboard(train, valid, threshold: float = 0.5):
    """Fit every candidate on train, rank on valid by average precision."""
    import pandas as pd

    fitted: dict[str, Any] = {}
    rows: list[dict[str, Any]] = []
    for name, model in candidates().items():
        pipe = build_pipeline(model)
        pipe.fit(train[FEATURE_COLUMNS], train[LABEL])
        fitted[name] = pipe
        rows.append({"model": name, **evaluate(pipe, valid, threshold=threshold)})
    board = (
        pd.DataFrame(rows)
        .sort_values("avg_precision", ascending=False, kind="stable")
        .reset_index(drop=True)
    )
    return board, fitted
