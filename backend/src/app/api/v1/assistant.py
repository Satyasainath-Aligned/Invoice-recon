"""Documentation / policy RAG assistant endpoint (Module 20)."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app.core.ml_bridge import ensure_ml_on_path
from app.core.security import require_role

ensure_ml_on_path()
from recon_ml.llm.client import get_llm
from recon_ml.llm.rag import ask

router = APIRouter(prefix="/assistant", tags=["assistant"])
VIEWER = [Depends(require_role("viewer"))]


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    k: int = Field(default=3, ge=1, le=8)


class AskOut(BaseModel):
    answer: str
    sources: list[str]
    confident: bool
    provider: str


@router.post("/ask", response_model=AskOut, dependencies=VIEWER)
def ask_assistant(body: AskIn, request: Request) -> dict[str, Any]:
    """Answer a question strictly from project documentation (auto-reindexes on doc edits)."""
    llm = get_llm()
    answer, reply, _chunks = ask(body.question, request.app.state.retriever, llm, k=body.k)
    return {
        **answer.model_dump(),
        "provider": reply.model if reply is not None else llm.name,
    }
