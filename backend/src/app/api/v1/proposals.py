"""Human-in-the-loop agent proposals: list, draft, approve, reject."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.security import require_role
from app.models.proposal import (
    ProposalCreateIn,
    ProposalOut,
    ProposalReviewIn,
    ProposalStatus,
    ProposalSummaryOut,
    ProposalType,
)

router = APIRouter(prefix="/proposals", tags=["proposals"])
VIEWER = [Depends(require_role("viewer"))]


@router.get("", response_model=list[ProposalOut], dependencies=VIEWER)
def list_proposals(
    request: Request,
    status: ProposalStatus | None = None,
    proposal_type: ProposalType | None = None,
    limit: int = Query(default=100, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Agent drafts, newest first. Pending ones carry live warnings computed against the current ledger."""
    return request.app.state.proposal_service.list_proposals(status=status, proposal_type=proposal_type, limit=limit)


# Declared before `/{proposal_id}` so "summary" is never parsed as an id.
@router.get("/summary", response_model=ProposalSummaryOut, dependencies=VIEWER)
def proposals_summary(request: Request) -> dict[str, Any]:
    """Counts per status, how many pending drafts are blocked, and the age of the oldest pending one."""
    return request.app.state.proposal_service.summary()


@router.get("/{proposal_id}", response_model=ProposalOut, dependencies=VIEWER)
def get_proposal(request: Request, proposal_id: int) -> dict[str, Any]:
    return request.app.state.proposal_service.get_proposal(proposal_id)


@router.post("", response_model=ProposalOut, status_code=201)
def create_proposal(
    request: Request,
    response: Response,
    body: ProposalCreateIn,
    user: dict[str, Any] = Depends(require_role("clerk")),
) -> dict[str, Any]:
    """Draft an action as `pending`. Nothing is executed. 409 if the vendor is do-not-contact or a draft exists."""
    created = request.app.state.proposal_service.create(body, actor_user_id=user["user_id"])
    response.headers["Location"] = f"/api/v1/proposals/{created['proposal_id']}"
    return created


@router.post("/{proposal_id}/approve", response_model=ProposalOut)
def approve_proposal(
    request: Request,
    proposal_id: int,
    body: ProposalReviewIn = ProposalReviewIn(),
    user: dict[str, Any] = Depends(require_role("clerk")),
) -> dict[str, Any]:
    """Execute the drafted action through the deterministic service, mark approved, and audit-log it."""
    return request.app.state.proposal_service.approve(proposal_id, note=body.note, actor_user_id=user["user_id"])


@router.post("/{proposal_id}/reject", response_model=ProposalOut)
def reject_proposal(
    request: Request,
    proposal_id: int,
    body: ProposalReviewIn = ProposalReviewIn(),
    user: dict[str, Any] = Depends(require_role("clerk")),
) -> dict[str, Any]:
    """Mark the draft rejected and audit-log it. The ledger is not touched."""
    return request.app.state.proposal_service.reject(proposal_id, note=body.note, actor_user_id=user["user_id"])
