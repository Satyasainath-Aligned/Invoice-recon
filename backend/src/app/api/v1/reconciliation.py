"""Reconciliation execution, history, matches, and manual matching endpoints."""
from typing import Any

from fastapi import APIRouter, Depends, Request

from app.core.security import require_role
from app.models.reconciliation import (
    ManualMatchIn,
    MatchOut,
    MatchType,
    ReconcileRunOut,
    ReconcileRunRequest,
)

router = APIRouter(prefix="/reconcile", tags=["reconciliation"])
VIEWER = [Depends(require_role("viewer"))]
CLERK = require_role("clerk")


@router.post("/run", response_model=ReconcileRunOut)
def run_reconciliation(
    request: Request,
    body: ReconcileRunRequest | None = None,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Execute the reconciliation engine across all invoices and payments (clerk+)."""
    tolerance = body.tolerance if body is not None else 0.5
    return request.app.state.reconciliation_service.run_reconciliation(
        actor_user_id=actor["user_id"],
        tolerance=tolerance,
    )


@router.get("/runs", response_model=list[ReconcileRunOut], dependencies=VIEWER)
def list_runs(request: Request) -> list[dict[str, Any]]:
    """List recent reconciliation run summaries."""
    return request.app.state.reconciliation_service.list_runs()


@router.get("/matches", response_model=list[MatchOut], dependencies=VIEWER)
def list_matches(
    request: Request,
    match_type: MatchType | None = None,
) -> list[dict[str, Any]]:
    """List linked invoice-to-payment matches."""
    return request.app.state.reconciliation_service.list_matches(match_type=match_type)


@router.post("/manual-match", response_model=MatchOut)
def manual_match(
    body: ManualMatchIn,
    request: Request,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Manually link an invoice and payment, resolving open missing/orphan flags (clerk+)."""
    return request.app.state.reconciliation_service.manual_match(
        invoice_id=body.invoice_id,
        payment_id=body.payment_id,
        note=body.note,
        actor_user_id=actor["user_id"],
    )
