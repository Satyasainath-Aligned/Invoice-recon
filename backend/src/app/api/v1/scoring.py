"""Real-time invoice exception-risk scoring endpoints (Modules 18-19)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from app.core.ml_bridge import ensure_ml_on_path
from app.core.security import require_role

ensure_ml_on_path()
from recon_ml.serve import load_model, model_status, score_one

router = APIRouter(prefix="/invoices", tags=["model"])
VIEWER = [Depends(require_role("viewer"))]


class ScoreIn(BaseModel):
    """Pre-match invoice features known at receipt time (no post-outcome leaks)."""

    vendor: str = Field(min_length=1, max_length=100)
    amount: float = Field(ge=0)
    line_count: int | None = Field(default=None, ge=1)
    lines: int | None = Field(default=None, ge=1, exclude=True)
    has_po: int | None = Field(default=None, ge=0, le=1)
    vendor_past_exceptions: int = Field(default=0, ge=0)
    vendor_recent_exception_rate: float | None = Field(default=None, ge=0, le=1)
    days_to_due: int | None = None
    origin: str = Field(default="unknown", min_length=1, max_length=50)

    @model_validator(mode="before")
    @classmethod
    def accept_legacy_lines(cls, value: Any) -> Any:
        if isinstance(value, dict):
            value = dict(value)
            if value.get("line_count") is None and value.get("lines") is not None:
                value["line_count"] = value["lines"]
        return value


class ScoreOut(BaseModel):
    score: float = Field(description="0 to 1 advisory exception-risk ranking score")
    flag: bool
    model: str
    threshold: float
    calibrated: bool
    score_warning: str | None = None


class ModelStatusOut(BaseModel):
    deployed: bool
    model_path: str
    model: str | None
    threshold: float
    trained_at: str | None
    calibrated: bool
    score_warning: str | None
    target_mode: str | None = None
    evaluation_summary: dict[str, Any] | None = None


@router.get("/score/status", response_model=ModelStatusOut, dependencies=VIEWER)
def get_score_model_status() -> dict[str, Any]:
    """Report deployed risk model status, calibration state, and warnings."""
    return model_status()


@router.post("/score", response_model=ScoreOut, dependencies=VIEWER)
def score_invoice(body: ScoreIn) -> dict[str, Any]:
    """Score one incoming invoice with the deployed risk model (advisory only)."""
    try:
        model = load_model()
    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="No model deployed yet. Collect labeled exceptions and run `python -m recon_ml.train` from `ml/`.",
        ) from None
    except ImportError:
        raise HTTPException(
            status_code=503,
            detail="ML dependencies are not installed. Install optional extras in `ml/`: `pip install .[risk]`.",
        ) from None

    status = model_status()
    scored = score_one(model, body.model_dump(), threshold=status["threshold"])
    return {
        **scored,
        "model": status["model"] or "unknown",
        "calibrated": status["calibrated"],
        "score_warning": status["score_warning"],
    }
