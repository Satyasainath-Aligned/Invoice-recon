"""Production agentic assistant endpoint (Modules 20-21): live DB tools, guardrails, gateway & tracing."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.core.ml_bridge import ensure_ml_on_path
from app.core.security import require_role

ensure_ml_on_path()
from recon_ml.llm.agent import run as run_agent
from recon_ml.llm.gateway import BudgetExceeded, Gateway, from_env
from recon_ml.llm.guardrails import check_input, check_output, redact_pii
from recon_ml.llm.tools import Toolbox
from recon_ml.llm.tracing import load_prompt, new_trace_id, record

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
    tools: list[str]
    redacted: list[str]
    trace_id: str
    model: str
    prompt_version: str
    cached: bool
    cost: float
    latency_ms: int


class HistoryMessageOut(BaseModel):
    message_id: int
    role: str
    content: str
    meta: AskOut | None = None
    created_at: str


class ClearHistoryOut(BaseModel):
    deleted: int


def gateway_for(app: Any) -> Gateway:
    """Keep one gateway per app instance so caching and budget enforcement are shared."""
    if getattr(app.state, "gateway", None) is None:
        app.state.gateway = from_env()
    return app.state.gateway


@router.post("/ask", response_model=AskOut)
def ask_assistant(
    body: AskIn,
    request: Request,
    user: dict[str, Any] = Depends(require_role("viewer")),
) -> dict[str, Any]:
    """Answer docs or live DB questions through guardrails, PII redaction, gateway, and tracing."""
    trace_id = new_trace_id()
    gateway = gateway_for(request.app)

    verdict = check_input(body.question)
    if not verdict.allowed:
        record({"trace_id": trace_id, "outcome": "refused", "reason": verdict.reason})
        raise HTTPException(status_code=400, detail=f"Question refused: {verdict.reason}")

    question, redacted = redact_pii(body.question)
    template, prompt_version, prompt_hash = load_prompt()
    first_call_idx = len(gateway.calls)
    toolbox = Toolbox(
        invoice_repo=request.app.state.invoice_repo,
        recon_repo=request.app.state.recon_repo,
        retriever=request.app.state.retriever,
        data_index=getattr(request.app.state, "rag_service", None),
    )

    try:
        result, _replies = run_agent(question, toolbox, gateway, template=template, k=body.k)
    except BudgetExceeded as err:
        record({"trace_id": trace_id, "outcome": "over_budget", "reason": str(err)})
        raise HTTPException(status_code=429, detail=str(err)) from None

    answer, out_verdict = check_output(result.answer)
    calls = gateway.calls[first_call_idx:]
    tools_used = [step["tool"] for step in result.steps]
    total_cost = round(sum(c["cost"] for c in calls), 6)
    total_latency = sum(c["latency_ms"] for c in calls)
    model_name = calls[-1]["model"] if calls else ""

    record(
        {
            "trace_id": trace_id,
            "outcome": "answered",
            "question": question,
            "redacted": redacted,
            "prompt_version": prompt_version,
            "prompt_hash": prompt_hash,
            "tools": tools_used,
            "calls": calls,
            "cost": total_cost,
            "latency_ms": total_latency,
            "output_check": out_verdict.reason,
        }
    )

    response = {
        "answer": answer,
        "sources": result.sources,
        "confident": result.confident,
        "provider": model_name,
        "tools": tools_used,
        "redacted": redacted,
        "trace_id": trace_id,
        "model": model_name,
        "prompt_version": prompt_version,
        "cached": bool(calls) and all(c["cached"] for c in calls),
        "cost": total_cost,
        "latency_ms": total_latency,
    }
    assistant_repo = request.app.state.assistant_repo
    assistant_repo.append(user["user_id"], "user", question)
    assistant_repo.append(user["user_id"], "assistant", answer, meta=response)
    return response


@router.get("/history", response_model=list[HistoryMessageOut])
def get_assistant_history(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    user: dict[str, Any] = Depends(require_role("viewer")),
) -> list[dict[str, Any]]:
    """Return the signed-in user's persisted (PII-redacted) assistant chat history."""
    return request.app.state.assistant_repo.list_for_user(user["user_id"], limit=limit)


@router.delete("/history", response_model=ClearHistoryOut)
def clear_assistant_history(
    request: Request,
    user: dict[str, Any] = Depends(require_role("viewer")),
) -> dict[str, int]:
    """Delete the signed-in user's persisted assistant chat history."""
    deleted = request.app.state.assistant_repo.clear_for_user(user["user_id"])
    return {"deleted": deleted}
