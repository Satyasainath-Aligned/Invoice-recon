"""Ingestion status and quarantine inspection/reprocessing endpoints."""
from typing import Any

from fastapi import APIRouter, Depends, Request

from app.core.security import require_role
from app.models.pipeline import PipelineStatusOut, QuarantineOut, QuarantineStatus, ReprocessIn, SourceType

router = APIRouter(prefix="/pipeline", tags=["pipeline"])
VIEWER = [Depends(require_role("viewer"))]
CLERK = require_role("clerk")


@router.get("/status", response_model=PipelineStatusOut, dependencies=VIEWER)
def pipeline_status(request: Request) -> dict[str, Any]:
    """Return record counts and quarantine queue totals."""
    return request.app.state.ingestion_service.status_summary()


@router.get("/quarantine", response_model=list[QuarantineOut], dependencies=VIEWER)
def list_quarantine(
    request: Request,
    status: QuarantineStatus | None = None,
    source_type: SourceType | None = None,
) -> list[dict[str, Any]]:
    """List quarantined rows with optional status and source_type filters."""
    return request.app.state.payment_repo.list_quarantine(
        status=status,
        source_type=source_type,
    )


@router.post("/quarantine/{quarantine_id}/reprocess", response_model=QuarantineOut)
def reprocess_quarantine(
    quarantine_id: int,
    body: ReprocessIn,
    request: Request,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Re-validate a corrected quarantined row and upsert it into the target table."""
    return request.app.state.ingestion_service.reprocess_quarantine(
        quarantine_id,
        body.payload,
        actor["user_id"],
    )


@router.post("/quarantine/{quarantine_id}/discard", response_model=QuarantineOut)
def discard_quarantine(
    quarantine_id: int,
    request: Request,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Mark a pending quarantine row as discarded."""
    return request.app.state.ingestion_service.discard_quarantine(
        quarantine_id,
        actor["user_id"],
    )
