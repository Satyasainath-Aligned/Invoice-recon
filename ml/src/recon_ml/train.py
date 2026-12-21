"""Champion/challenger training & promotion script (Modules 18-19).

Run from `invoice-reconciliation-app/ml`:
    $env:PYTHONPATH = "src"
    python -m recon_ml.train
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine

from recon_ml.evaluate import check_data_readiness, evaluate_holdout, passes_promotion_gate
from recon_ml.features import DEFAULT_DB_PATH, DEFAULT_MODELS_DIR, FEATURE_COLUMNS, extract_training_rows
from recon_ml.pipeline import LABEL, dynamic_three_way_split, leaderboard, rule_baseline, scores


def _get_engine(database_url: str | None = None):
    url = database_url or os.environ.get("DATABASE_URL", "").strip() or f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    kwargs = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
    return create_engine(url, future=True, **kwargs)


def pick_champion(board, rule_recall: float) -> str | None:
    eligible = board[(board["model"] != "always_majority") & (board["recall"] >= rule_recall)]
    if eligible.empty:
        return None
    return str(eligible.iloc[0]["model"])


def _maybe_log_mlflow(name: str, params: dict, metrics: dict, tags: dict) -> str | None:
    if os.environ.get("MLFLOW_ENABLED", "false").lower() != "true":
        return None
    try:
        import mlflow
    except ImportError:
        return None
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "sqlite:///mlflow.db"))
    mlflow.set_experiment(os.environ.get("MLFLOW_EXPERIMENT", "invoice-reconciliation-risk"))
    with mlflow.start_run(run_name=name) as run:
        mlflow.log_params(params)
        mlflow.log_metrics(metrics)
        mlflow.set_tags(tags)
        return run.info.run_id


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def train_and_promote(
    *,
    database_url: str | None = None,
    models_dir: Path = DEFAULT_MODELS_DIR,
    min_rows: int = 200,
    min_positives: int = 20,
    threshold: float = 0.5,
) -> dict[str, Any]:
    """Train on the live DB, evaluate chronologically, and atomically swap only if gated."""
    engine = _get_engine(database_url)
    try:
        rows = extract_training_rows(engine)
    finally:
        engine.dispose()

    readiness = check_data_readiness(rows, min_rows=min_rows, min_positives=min_positives)
    if not readiness["ready"]:
        return {"promoted": False, "stage": "data_readiness", "readiness": readiness}

    import joblib
    import pandas as pd

    df = pd.DataFrame(rows)
    train, valid, holdout, cutoffs = dynamic_three_way_split(df)
    rule_valid = scores(valid[LABEL], rule_baseline(valid))
    board, fitted = leaderboard(train, valid, threshold=threshold)

    run_ids: dict[str, str | None] = {}
    for rec in board.to_dict("records"):
        params = {
            k: v
            for k, v in fitted[rec["model"]].named_steps["model"].get_params().items()
            if isinstance(v, (int, float, str, bool)) and v is not None
        }
        metrics = {k: rec[k] for k in ("avg_precision", "recall", "precision")}
        run_ids[rec["model"]] = _maybe_log_mlflow(
            rec["model"],
            params,
            metrics,
            {"features": ",".join(FEATURE_COLUMNS), **cutoffs},
        )

    champ_name = pick_champion(board, rule_valid["recall"])
    if champ_name is None:
        return {
            "promoted": False,
            "stage": "validation_vs_rule",
            "rule_on_validation": {"precision": rule_valid["precision"], "recall": rule_valid["recall"]},
            "leaderboard": board.to_dict("records"),
        }

    dev = pd.concat([train, valid], ignore_index=True)
    final_model, eval_report = evaluate_holdout(fitted[champ_name], dev, holdout, threshold=threshold)
    passed, gate_reasons = passes_promotion_gate(eval_report)
    if not passed:
        return {
            "promoted": False,
            "stage": "promotion_gate",
            "champion_candidate": champ_name,
            "reasons": gate_reasons,
            "evaluation": eval_report,
        }

    models_dir.mkdir(parents=True, exist_ok=True)
    tmp_model = models_dir / "final.joblib.tmp"
    joblib.dump(final_model, tmp_model)
    os.replace(tmp_model, models_dir / "final.joblib")

    card = {
        "champion": champ_name,
        "label": LABEL,
        "features": FEATURE_COLUMNS,
        "threshold": threshold,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "cutoffs": cutoffs,
        "rows": readiness["rows"],
        "positives": readiness["positives"],
        "calibrated": eval_report["calibrated"],
        "score_warning": eval_report["score_warning"],
        "mlflow_run_id": run_ids.get(champ_name),
    }
    _atomic_write_bytes(models_dir / "champion.json", json.dumps(card, indent=2).encode("utf-8"))
    _atomic_write_bytes(models_dir / "evaluation.json", json.dumps(eval_report, indent=2).encode("utf-8"))
    return {"promoted": True, "card": card, "evaluation": eval_report}


if __name__ == "__main__":
    print(json.dumps(train_and_promote(), indent=2))
