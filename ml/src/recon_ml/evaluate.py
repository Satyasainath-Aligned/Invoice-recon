"""Honest evaluation, calibration, fairness checks, and promotion gates (Module 19)."""
from __future__ import annotations

from typing import Any

from recon_ml.features import FEATURE_COLUMNS
from recon_ml.pipeline import LABEL, evaluate, rule_baseline, scores

BINS = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
DEFAULT_MIN_ROWS = 200
DEFAULT_MIN_HOLDOUT_POSITIVES = 10


def check_data_readiness(
    rows: list[dict[str, Any]],
    *,
    min_rows: int = DEFAULT_MIN_ROWS,
    min_positives: int = 20,
) -> dict[str, Any]:
    """Gate before training: prevent meaningless models on tiny or unlabeled DBs."""
    total = len(rows)
    positives = sum(int(r.get(LABEL, 0)) for r in rows)
    reasons: list[str] = []
    if total < min_rows:
        reasons.append(f"Need at least {min_rows} labeled invoices (found {total}).")
    if positives < min_positives:
        reasons.append(f"Need at least {min_positives} exception rows (found {positives}).")
    if total > 0 and positives == total:
        reasons.append("Dataset has only positive labels; need both classes (0 and 1).")
    return {"ready": len(reasons) == 0, "rows": total, "positives": positives, "reasons": reasons}


def time_cv(champion, dev, n_splits: int = 4) -> dict[str, Any]:
    from sklearn.base import clone
    from sklearn.metrics import average_precision_score
    from sklearn.model_selection import TimeSeriesSplit

    dates = sorted(dev["event_date"].astype(str).unique())
    split_count = min(n_splits, len(dates) - 1)
    if split_count < 2:
        return {
            "folds": [],
            "mean": None,
            "std": None,
            "reason": "Not enough distinct dates for at least two chronological CV folds.",
        }

    date_series = dev["event_date"].astype(str)
    fold_reports: list[dict[str, Any]] = []
    fold_scores: list[float] = []
    for fold_number, (train_date_idx, valid_date_idx) in enumerate(
        TimeSeriesSplit(n_splits=split_count).split(dates), start=1
    ):
        train_dates = {dates[index] for index in train_date_idx}
        valid_dates = {dates[index] for index in valid_date_idx}
        train_mask = date_series.isin(train_dates)
        valid_mask = date_series.isin(valid_dates)
        y_train = dev.loc[train_mask, LABEL]
        y_valid = dev.loc[valid_mask, LABEL]
        fold: dict[str, Any] = {
            "fold": fold_number,
            "train_rows": int(train_mask.sum()),
            "valid_rows": int(valid_mask.sum()),
            "train_positives": int(y_train.sum()),
            "valid_positives": int(y_valid.sum()),
            "avg_precision": None,
        }
        if y_train.nunique() < 2:
            fold["reason"] = "Training fold contains only one label class."
        elif int(y_valid.sum()) == 0:
            fold["reason"] = "Validation fold contains no positive labels."
        else:
            model = clone(champion).fit(dev.loc[train_mask, FEATURE_COLUMNS], y_train)
            probabilities = model.predict_proba(dev.loc[valid_mask, FEATURE_COLUMNS])[:, 1]
            average_precision = float(average_precision_score(y_valid, probabilities))
            fold["avg_precision"] = round(average_precision, 3)
            fold_scores.append(average_precision)
        fold_reports.append(fold)

    return {
        "folds": fold_reports,
        "mean": round(sum(fold_scores) / len(fold_scores), 3) if fold_scores else None,
        "std": (
            round(
                (sum((score - sum(fold_scores) / len(fold_scores)) ** 2 for score in fold_scores)
                 / len(fold_scores))
                ** 0.5,
                3,
            )
            if fold_scores
            else None
        ),
    }


def calibration_table(y, proba) -> list[dict[str, Any]]:
    import pandas as pd

    band = pd.cut(proba, BINS, include_lowest=True)
    grouped = (
        pd.DataFrame({"score": proba, "actual": y.to_numpy()})
        .groupby(band, observed=False)
        .agg(rows=("actual", "size"), predicted=("score", "mean"), actual=("actual", "mean"))
        .round(3)
    )
    records = []
    for interval, row in grouped.iterrows():
        records.append(
            {
                "band": str(interval),
                "rows": int(row["rows"]),
                "predicted": None if pd.isna(row["predicted"]) else float(row["predicted"]),
                "actual": None if pd.isna(row["actual"]) else float(row["actual"]),
            }
        )
    return records


def recall_by_group(df, y_pred, group_col: str) -> dict[str, float | str]:
    out: dict[str, float | str] = {}
    for value in sorted(df[group_col].astype(str).unique()):
        mask = df[group_col].astype(str) == value
        sub_y = df.loc[mask, LABEL]
        if int((sub_y == 1).sum()) == 0:
            out[value] = "n/a"
        else:
            out[value] = scores(sub_y, y_pred.loc[mask])["recall"]
    return out


def feature_impact(model, rows) -> list[list[Any]]:
    if rows[LABEL].nunique() < 2:
        return []
    from sklearn.inspection import permutation_importance

    result = permutation_importance(
        model,
        rows[FEATURE_COLUMNS],
        rows[LABEL],
        scoring="average_precision",
        n_repeats=10,
        random_state=0,
    )
    pairs = [[name, round(float(drop), 3)] for name, drop in zip(FEATURE_COLUMNS, result.importances_mean)]
    return sorted(pairs, key=lambda pair: pair[1], reverse=True)


def evaluate_holdout(champion, dev, holdout, threshold: float = 0.5) -> dict[str, Any]:
    import pandas as pd
    from sklearn.base import clone
    from sklearn.metrics import average_precision_score, brier_score_loss

    cv = time_cv(champion, dev)
    model = clone(champion).fit(dev[FEATURE_COLUMNS], dev[LABEL])
    model_scores = evaluate(model, holdout, threshold=threshold)
    rule_pred = rule_baseline(holdout)
    rule_scores = scores(holdout[LABEL], rule_pred)
    rule_scores["avg_precision"] = (
        round(float(average_precision_score(holdout[LABEL], rule_pred)), 3)
        if holdout[LABEL].nunique() > 1
        else 0.0
    )

    proba = model.predict_proba(holdout[FEATURE_COLUMNS])[:, 1]
    pred = pd.Series((proba >= threshold).astype(int), index=holdout.index)
    cal = calibration_table(holdout[LABEL], proba)
    brier = round(float(brier_score_loss(holdout[LABEL], proba)), 3)

    non_empty = [b for b in cal if b["rows"] > 0 and b["predicted"] is not None and b["actual"] is not None]
    calibrated = False
    if holdout[LABEL].nunique() > 1 and non_empty:
        top = non_empty[-1]
        calibrated = abs(top["predicted"] - top["actual"]) <= 0.15

    fairness = {
        "by_vendor": {
            "model": recall_by_group(holdout, pred, "vendor"),
            "rule": recall_by_group(holdout, rule_pred, "vendor"),
        },
        "by_origin": {
            "model": recall_by_group(holdout, pred, "origin"),
            "rule": recall_by_group(holdout, rule_pred, "origin"),
        },
    }

    impact = feature_impact(model, holdout)
    return model, {
        "cv": cv,
        "holdout": {
            "rows": int(len(holdout)),
            "positives": int((holdout[LABEL] == 1).sum()),
            "model": model_scores,
            "rule": {
                "avg_precision": rule_scores["avg_precision"],
                "precision": rule_scores["precision"],
                "recall": rule_scores["recall"],
            },
        },
        "brier": brier,
        "calibration": cal,
        "calibrated": calibrated,
        "score_warning": (
            None
            if calibrated
            else (
                "Calibration could not be assessed because holdout has only one label class; "
                "scores are advisory rankings, not true % probabilities."
                if holdout[LABEL].nunique() < 2
                else "Scores are uncalibrated rankings (not true % probabilities). Do not display as percentages."
            )
        ),
        "impact": impact,
        "impact_warning": (
            None
            if impact
            else "Permutation importance is unavailable because holdout has only one label class."
        ),
        "fairness": fairness,
    }


def passes_promotion_gate(
    report: dict[str, Any],
    *,
    min_holdout_positives: int = DEFAULT_MIN_HOLDOUT_POSITIVES,
    min_precision_ratio: float = 0.8,
) -> tuple[bool, list[str]]:
    """Refuse to overwrite the live model unless the candidate passes all production gates."""
    reasons: list[str] = []
    hold = report["holdout"]
    if hold["positives"] < min_holdout_positives:
        reasons.append(f"Holdout has too few positives ({hold['positives']} < {min_holdout_positives}).")
    if hold["model"]["recall"] < hold["rule"]["recall"]:
        reasons.append(
            f"Model recall ({hold['model']['recall']}) is below rule baseline ({hold['rule']['recall']})."
        )
    rule_prec = hold["rule"]["precision"]
    if rule_prec > 0 and hold["model"]["precision"] < rule_prec * min_precision_ratio:
        reasons.append(
            f"Model precision ({hold['model']['precision']}) dropped too far below rule ({rule_prec})."
        )
    return len(reasons) == 0, reasons
