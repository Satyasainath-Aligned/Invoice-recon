"""Champion/challenger training & promotion script (Modules 18-19).

Run from `invoice-reconciliation-app/ml`:
    $env:PYTHONPATH = "src"
    python -m recon_ml.train
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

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
    target_mode: Literal["any", "high_impact"] = "any",
) -> dict[str, Any]:
    """Train on the live DB, evaluate chronologically, and atomically swap only if gated."""
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1.")
    if min_rows < 1 or min_positives < 1:
        raise ValueError("min_rows and min_positives must be positive integers.")
    engine = _get_engine(database_url)
    try:
        rows = extract_training_rows(engine, target_mode=target_mode)
    finally:
        engine.dispose()

    readiness = check_data_readiness(rows, min_rows=min_rows, min_positives=min_positives)
    positives = readiness["positives"]
    report: dict[str, Any] = {
        "target_mode": target_mode,
        "label": LABEL,
        "data": {
            "rows": readiness["rows"],
            "positives": positives,
            "positive_rate": round(positives / readiness["rows"], 4) if readiness["rows"] else 0.0,
        },
        "readiness": readiness,
        "split": None,
        "split_summary": None,
        "validation": None,
        "evaluation": None,
        "gate": {
            "verdict": "BLOCKED",
            "stage": "data_readiness",
            "reasons": readiness["reasons"],
        },
    }
    if not readiness["ready"]:
        return {"promoted": False, **report}

    import joblib
    import pandas as pd

    df = pd.DataFrame(rows)
    train, valid, holdout, cutoffs = dynamic_three_way_split(df)
    report["split_summary"] = {
        "train": {
            "rows": int(len(train)),
            "positives": int(train[LABEL].sum()),
        },
        "validation": {
            "rows": int(len(valid)),
            "positives": int(valid[LABEL].sum()),
        },
        "holdout": {
            "rows": int(len(holdout)),
            "positives": int(holdout[LABEL].sum()),
        },
    }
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
            {"features": ",".join(FEATURE_COLUMNS), "target_mode": target_mode, **cutoffs},
        )

    report["split"] = cutoffs
    report["validation"] = {
        "rows": int(len(valid)),
        "positives": int(valid[LABEL].sum()),
        "leaderboard": board.to_dict("records"),
        "rule_baseline": {
            "precision": rule_valid["precision"],
            "recall": rule_valid["recall"],
        },
    }

    champ_name = pick_champion(board, rule_valid["recall"])
    if champ_name is None:
        diagnostic_name = next(
            (str(name) for name in board["model"].tolist() if name != "always_majority"),
            None,
        )
        if diagnostic_name is not None:
            dev = pd.concat([train, valid], ignore_index=True)
            _, report["evaluation"] = evaluate_holdout(
                fitted[diagnostic_name], dev, holdout, threshold=threshold
            )
        report["gate"] = {
            "verdict": "BLOCKED",
            "stage": "validation_vs_rule",
            "reasons": [
                "No non-baseline candidate met the rule baseline recall on validation data."
            ],
        }
        report["champion_candidate"] = diagnostic_name
        return {"promoted": False, **report}

    dev = pd.concat([train, valid], ignore_index=True)
    final_model, eval_report = evaluate_holdout(fitted[champ_name], dev, holdout, threshold=threshold)
    passed, gate_reasons = passes_promotion_gate(eval_report)
    report["evaluation"] = eval_report
    report["champion_candidate"] = champ_name
    if not passed:
        report["gate"] = {
            "verdict": "BLOCKED",
            "stage": "promotion_gate",
            "reasons": gate_reasons,
        }
        return {"promoted": False, **report}

    models_dir.mkdir(parents=True, exist_ok=True)
    tmp_model = models_dir / "final.joblib.tmp"
    joblib.dump(final_model, tmp_model)
    os.replace(tmp_model, models_dir / "final.joblib")

    holdout = eval_report["holdout"]
    evaluation_summary = {
        "holdout_avg_precision": holdout["model"]["avg_precision"],
        "holdout_precision": holdout["model"]["precision"],
        "holdout_recall": holdout["model"]["recall"],
        "rule_avg_precision": holdout["rule"]["avg_precision"],
        "rule_precision": holdout["rule"]["precision"],
        "rule_recall": holdout["rule"]["recall"],
        "brier": eval_report["brier"],
        "calibrated": eval_report["calibrated"],
    }
    card = {
        "champion": champ_name,
        "label": LABEL,
        "target_mode": target_mode,
        "features": FEATURE_COLUMNS,
        "threshold": threshold,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "cutoffs": cutoffs,
        "rows": readiness["rows"],
        "positives": readiness["positives"],
        "calibrated": eval_report["calibrated"],
        "score_warning": eval_report["score_warning"],
        "evaluation_summary": evaluation_summary,
        "mlflow_run_id": run_ids.get(champ_name),
    }
    _atomic_write_bytes(models_dir / "champion.json", json.dumps(card, indent=2).encode("utf-8"))
    report["gate"] = {"verdict": "PROMOTED", "stage": "promotion_gate", "reasons": []}
    report["card"] = card
    _atomic_write_bytes(models_dir / "evaluation.json", json.dumps(report, indent=2).encode("utf-8"))
    return {"promoted": True, **report}


def main(argv: list[str] | None = None) -> dict[str, Any]:
    parser = argparse.ArgumentParser(description="Train, evaluate, and gate the exception-risk model.")
    parser.add_argument("--target", choices=("any", "high_impact"), default="any")
    parser.add_argument("--min-rows", type=int, default=200)
    parser.add_argument("--min-positives", type=int, default=20)
    parser.add_argument("--threshold", type=float, default=0.5)
    args = parser.parse_args(argv)
    report = train_and_promote(
        target_mode=args.target,
        min_rows=args.min_rows,
        min_positives=args.min_positives,
        threshold=args.threshold,
    )
    print(json.dumps(report, indent=2, default=str))
    return report


if __name__ == "__main__":
    main()
