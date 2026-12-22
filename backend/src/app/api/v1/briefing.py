"""Daily AP Briefing endpoint."""
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.ml_bridge import ensure_ml_on_path
from app.core.security import require_role
from app.services.briefing_service import build_daily_briefing

ensure_ml_on_path()
from recon_ml.serve import model_status

router = APIRouter(prefix="/briefing", tags=["briefing"])


class BriefingOut(BaseModel):
    headline: str
    highlights: list[str]
    risks: list[str]
    recommended_actions: list[str]
    generated_at: datetime


@router.get("/daily", response_model=BriefingOut, dependencies=[Depends(require_role("viewer"))])
def daily_briefing(request: Request) -> dict[str, Any]:
    """Return today's briefing (viewer and above)."""
    dashboard = request.app.state.dashboard_service
    return build_daily_briefing(
        dashboard.get_summary(),
        dashboard.get_aging(),
        dashboard.get_charts(),
        request.app.state.sync_service.status(),
        model_status(),
    )