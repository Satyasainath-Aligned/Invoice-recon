"""Multi-source real-data sync status and manual trigger endpoints."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.security import require_role

router = APIRouter(prefix="/sync", tags=["sync"])
VIEWER = [Depends(require_role("viewer"))]


class SyncSourceInfo(BaseModel):
    id: str
    label: str
    dataset: str
    description: str


class SyncRunIn(BaseModel):
    source: str | None = Field(default="all", max_length=40)
    limit: int | None = Field(default=None, ge=1, le=2000)


class SyncSummaryOut(BaseModel):
    trigger: str
    sources: list[str]
    fetched_invoices: int
    fetched_payments: int
    upserted_invoices: int
    upserted_payments: int
    quarantined_rows: int
    run_id: int
    matched_count: int
    exception_count: int
    since: str | None = None


class SyncStatusOut(BaseModel):
    source: str
    enabled: bool
    interval_hours: int
    default_limit: int
    enabled_sources: list[str]
    available_sources: list[SyncSourceInfo]
    running: bool
    last_run_at: str | None
    last_status: str
    last_summary: SyncSummaryOut | None
    last_error: str | None
    next_run_at: str | None
    consecutive_failures: int = 0
    synced_through: str | None = None


@router.get("/status", response_model=SyncStatusOut, dependencies=VIEWER)
def get_sync_status(request: Request) -> dict[str, Any]:
    """Return multi-source real-data auto-sync schedule and last run status."""
    return request.app.state.sync_service.status()


@router.post("/run", response_model=SyncStatusOut)
def trigger_sync(
    request: Request,
    body: SyncRunIn = SyncRunIn(),
    user: dict[str, Any] = Depends(require_role("clerk")),
) -> dict[str, Any]:
    """Fetch fresh real records from one or all public sources, ingest, and re-run reconciliation."""
    result = request.app.state.sync_service.run_sync(
        source=body.source,
        limit=body.limit,
        actor_user_id=user["user_id"],
        trigger="manual",
    )
    if not result["started"]:
        raise HTTPException(status_code=409, detail=result["reason"])
    if not result["ok"]:
        raise HTTPException(status_code=502, detail=f"Real-data sync failed: {result['error']}")
    return result["status"]
