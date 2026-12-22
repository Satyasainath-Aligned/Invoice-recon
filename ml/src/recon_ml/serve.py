"""Hot-reloading model loader and scoring helpers (Module 19)."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from recon_ml.features import DEFAULT_MODELS_DIR, FEATURE_COLUMNS, add_features, add_features_row

DEFAULT_MODEL_PATH = DEFAULT_MODELS_DIR / "final.joblib"
DEFAULT_THRESHOLD = 0.5

_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {"path": None, "mtime_ns": None, "model": None}


def get_model_path() -> Path:
    return Path(os.environ.get("MODEL_PATH", str(DEFAULT_MODEL_PATH)))


def load_model(path: Path | None = None):
    """Load the deployed model, automatically reloading if the file changed on disk."""
    target = path or get_model_path()
    if not target.exists():
        raise FileNotFoundError(f"No model deployed at {target}")
    mtime_ns = target.stat().st_mtime_ns
    with _LOCK:
        if (
            _CACHE["path"] != str(target)
            or _CACHE["mtime_ns"] != mtime_ns
            or _CACHE["model"] is None
        ):
            import joblib

            _CACHE["model"] = joblib.load(target)
            _CACHE["path"] = str(target)
            _CACHE["mtime_ns"] = mtime_ns
        return _CACHE["model"]


def load_model_card(path: Path | None = None) -> dict[str, Any] | None:
    target = path or get_model_path()
    card_path = target.parent / "champion.json"
    if not card_path.exists():
        return None
    try:
        return json.loads(card_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def model_status(path: Path | None = None) -> dict[str, Any]:
    target = path or get_model_path()
    card = load_model_card(target)
    deployed = target.exists()
    return {
        "deployed": deployed,
        "model_path": str(target),
        "model": card.get("champion") if card else ("unknown" if deployed else None),
        "threshold": float(card.get("threshold", DEFAULT_THRESHOLD)) if card else DEFAULT_THRESHOLD,
        "trained_at": card.get("trained_at") if card else None,
        "calibrated": bool(card.get("calibrated", False)) if card else False,
        "target_mode": card.get("target_mode") if card else None,
        "evaluation_summary": card.get("evaluation_summary") if card else None,
        "score_warning": (
            card.get("score_warning")
            if card
            else "No model deployed yet. Deterministic matching remains active."
        ),
    }


def score_frame(model, rows, threshold: float = DEFAULT_THRESHOLD):
    """Score a DataFrame using the exact same feature pipeline as training."""
    out = add_features(rows)
    out["score"] = model.predict_proba(out[FEATURE_COLUMNS])[:, 1].round(3)
    out["flag"] = (out["score"] >= threshold).astype(int)
    return out


def score_one(model, record: dict[str, Any], threshold: float = DEFAULT_THRESHOLD) -> dict[str, Any]:
    """Score one pre-match invoice record."""
    import pandas as pd

    prepared = add_features_row(record)
    frame = pd.DataFrame([prepared])
    result = score_frame(model, frame, threshold=threshold).iloc[0]
    return {"score": float(result["score"]), "flag": bool(result["flag"]), "threshold": threshold}
