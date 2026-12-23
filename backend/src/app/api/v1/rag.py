"""Inspect and maintain the assistant's embedding index over synced data."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from app.core.security import require_role

router = APIRouter(prefix="/rag", tags=["rag"])
VIEWER = [Depends(require_role("viewer"))]

Kind = Literal["vendor", "invoice", "payment", "exception", "source", "sync", "run", "overview"]


class RagStatusOut(BaseModel):
    embedder: str
    semantic: bool
    documents: int
    by_kind: dict[str, int]
    by_embedder: dict[str, int]
    last_indexed_at: str | None = None
    stale: bool
    in_memory_documents: int
    last_result: dict[str, Any] | None = None
    last_error: str | None = None
    vector_store: str = "database"
    chroma_documents: int | None = None
    vector_store_warning: str | None = None


class RagHitOut(BaseModel):
    id: str
    kind: str
    score: float
    text: str


class RagReindexIn(BaseModel):
    full: bool = False


@router.get("/status", response_model=RagStatusOut, dependencies=VIEWER)
def rag_status(request: Request) -> dict[str, Any]:
    """How many documents are embedded per kind, with which embedder, and whether the ledger has moved on."""
    return request.app.state.rag_service.status()


@router.get("/search", response_model=list[RagHitOut], dependencies=VIEWER)
def rag_search(
    request: Request,
    q: str = Query(min_length=3, max_length=300),
    kind: Kind | None = None,
    k: int = Query(default=5, ge=1, le=20),
) -> list[dict[str, Any]]:
    """Run the same hybrid (embedding + keyword + exact-ID) retrieval the assistant uses."""
    hits = request.app.state.rag_service.search(q, k=k, kinds=[kind] if kind else None)
    return [{"id": h.key, "kind": h.kind, "score": h.score, "text": h.text} for h in hits]


@router.post("/reindex")
def rag_reindex(
    request: Request,
    body: RagReindexIn = RagReindexIn(),
    user: dict[str, Any] = Depends(require_role("clerk")),
) -> dict[str, Any]:
    """Re-embed new or changed documents (or everything with `full`). Normally automatic after each sync."""
    result = request.app.state.rag_service.sync(full=body.full)
    request.app.state.audit_repo.log(
        user_id=user["user_id"],
        action="rag_reindex",
        entity_type="rag_index",
        entity_id="all",
        summary=(
            f"Re-indexed {result['documents']} documents ({result['embedded']} embedded, {result['removed']} removed) "
            f"with {result['embedder']}"
        ),
    )
    return result
