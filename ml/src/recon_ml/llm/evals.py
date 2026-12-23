"""Evaluation helpers and golden AP benchmark set for the RAG assistant (Modules 20-23)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from recon_ml.llm.chunking import DEFAULT_DOCS_DIR, Chunk
from recon_ml.llm.client import OfflineLLM, words
from recon_ml.llm.rag import ask
from recon_ml.llm.search import Retriever

# 22 golden AP questions spanning top-level docs AND nested docs/cloud/ & docs/observability/.
GOLDEN_AP_QUESTIONS: list[dict[str, Any]] = [
    {
        "question": "What are the three RBAC roles in ReconFlow and which is assigned on self-registration?",
        "doc": "architecture",
        "must": ["viewer"],
    },
    {
        "question": "What does the API layer in src/app/api/v1/ contain and what is forbidden there?",
        "doc": "architecture",
        "must": ["SQL"],
    },
    {
        "question": "Which directory holds the SQLAlchemy table schema and Alembic migrations?",
        "doc": "architecture",
        "must": ["schema.py"],
    },
    {
        "question": "What HTTP status code does POST /api/v1/invoices return when creating a duplicate invoice?",
        "doc": "api-spec-v1",
        "must": ["409"],
    },
    {
        "question": "Which endpoint downloads filtered exceptions as CSV or JSON?",
        "doc": "api-spec-v1",
        "must": ["export"],
    },
    {
        "question": "What minimum role is required to trigger POST /api/v1/reconcile/run?",
        "doc": "api-spec-v1",
        "must": ["clerk"],
    },
    {
        "question": "What JSON fields are included in every standardized API error response?",
        "doc": "api-spec-v1",
        "must": ["error"],
    },
    {
        "question": "Which endpoint returns the full paginated audit trail for admins?",
        "doc": "api-spec-v1",
        "must": ["audit-logs"],
    },
    {
        "question": "How does cleaning_service.py normalize currency amounts and vendor spaces?",
        "doc": "data-contracts",
        "must": ["whitespace"],
    },
    {
        "question": "What regex pattern must invoice_id match in the invoice data contract?",
        "doc": "data-contracts",
        "must": ["INV-"],
    },
    {
        "question": "Where are invalid invoice or payment rows stored when row-level validation fails?",
        "doc": "data-contracts",
        "must": ["quarantine_records"],
    },
    {
        "question": "What date range is allowed by the invoice contract due_date rule?",
        "doc": "data-contracts",
        "must": ["2026-01-01"],
    },
    {
        "question": "Which columns must be excluded as post-outcome leaks in problem-card?",
        "doc": "problem-card",
        "must": ["invoices.status"],
    },
    {
        "question": "What is the derived target label became_exception in the problem card?",
        "doc": "problem-card",
        "must": ["exceptions"],
    },
    {
        "question": "Why must uncalibrated class_weight balanced risk scores never be shown as percentages?",
        "doc": "problem-card",
        "must": ["score_warning"],
    },
    {
        "question": "Which four phased delivery milestones make up the feature analysis roadmap?",
        "doc": "feature-analysis",
        "must": ["Phase 1"],
    },
    {
        "question": "Why were both any and high_impact risk models blocked from promotion on holdout?",
        "doc": "ml-evaluation-report",
        "must": ["precision"],
    },
    {
        "question": "What does the AWS Staging environment run on and which database role does it use?",
        "doc": "cloud-environments",
        "must": ["Fargate"],
    },
    {
        "question": "Where are secrets stored in staging and prod cloud environments?",
        "doc": "cloud-environments",
        "must": ["Secrets Manager"],
    },
    {
        "question": "Which alert triggers when more than 5% of API requests return HTTP 5xx over 5 minutes?",
        "doc": "observability-runbook",
        "must": ["HighErrorRate"],
    },
    {
        "question": "What command should be re-run if logs show InsufficientPrivilege errors?",
        "doc": "observability-runbook",
        "must": ["app.db.roles"],
    },
    {
        "question": "Which helper compares table snapshots during a restore-data incident?",
        "doc": "observability-runbook",
        "must": ["compare_table_snapshots"],
    },
]

SAMPLE_RESOLVED_EXCEPTIONS: list[dict[str, Any]] = [
    {
        "exception_id": 901,
        "category": "value_mismatch",
        "status": "resolved",
        "invoice_id": "INV-2538661",
        "payment_id": "PAY-7701",
        "detail": "Bank wire short by 15.00 due to intermediary wire fee; contact ap@acme.example",
        "resolution_note": "Approved bank fee write-off under 25 tolerance and marked matched.",
    },
    {
        "exception_id": 902,
        "category": "name_mismatch",
        "status": "resolved",
        "invoice_id": "INV-2538662",
        "payment_id": "PAY-7702",
        "detail": "Payer displayed as Nova Logistics LLC instead of Nova Traders on ACH batch",
        "resolution_note": "Confirmed DBA alias via vendor onboarding file and linked payment.",
    },
    {
        "exception_id": 903,
        "category": "unknown_reference",
        "status": "dismissed",
        "invoice_id": None,
        "payment_id": "PAY-7703",
        "detail": "Payment reference PO-99881 missing invoice prefix; phone 9876543210",
        "resolution_note": "Reversed duplicate ACH credit memo after treasury confirmation.",
    },
]

GOLDEN_EXCEPTION_QUESTIONS: list[dict[str, Any]] = [
    {
        "question": "How was value_mismatch exception on INV-2538661 resolved?",
        "doc": "exc",
        "must": ["write-off"],
    },
    {
        "question": "What resolved the name_mismatch for Nova Logistics LLC on INV-2538662?",
        "doc": "exc",
        "must": ["DBA alias"],
    },
    {
        "question": "Why was unknown_reference exception for PO-99881 dismissed?",
        "doc": "exc",
        "must": ["credit memo"],
    },
]


def load_golden(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def recall_at_k(retriever: Retriever, golden: list[dict], k: int = 3) -> float:
    if not golden:
        return 0.0
    hits = sum(
        1 for item in golden
        if any(c.doc == item["doc"] for c in retriever.search(item["question"], k=k))
    )
    return round(hits / len(golden), 3)


def hit_rate(retriever: Retriever, golden: list[dict], k: int = 3) -> float:
    """Alias for `recall_at_k` kept for backward compatibility."""
    return recall_at_k(retriever, golden, k=k)


def mrr(retriever: Retriever, golden: list[dict], k: int = 3) -> float:
    """Compute Mean Reciprocal Rank@k across the golden evaluation set."""
    if not golden:
        return 0.0
    total_rr = 0.0
    for item in golden:
        chunks = retriever.search(item["question"], k=k)
        for rank, chunk in enumerate(chunks, start=1):
            if chunk.doc == item["doc"]:
                total_rr += 1.0 / rank
                break
    return round(total_rr / len(golden), 3)


def faithfulness(answer: str, context: list[Chunk]) -> float:
    a = set(words(answer))
    if not a:
        return 1.0
    c = {w for chunk in context for w in words(chunk.text)}
    return round(len(a & c) / len(a), 3)


def run_evals(retriever: Retriever, llm, golden: list[dict], k: int = 3) -> dict[str, float]:
    rows = []
    for item in golden:
        answer, _reply, chunks = ask(item["question"], retriever, llm, k=k)
        rr = 0.0
        for rank, chunk in enumerate(chunks, start=1):
            if chunk.doc == item["doc"]:
                rr = 1.0 / rank
                break
        rows.append(
            {
                "hit": any(c.doc == item["doc"] for c in chunks),
                "recall_at_k": any(c.doc == item["doc"] for c in chunks),
                "mrr": rr,
                "cited": any(s.split("#")[0] == item["doc"] for s in answer.sources),
                "keywords": all(m.lower() in answer.answer.lower() for m in item.get("must", [])),
                "faithful": faithfulness(answer.answer, chunks),
            }
        )
    n = len(rows) or 1
    return {
        key: round(sum(float(r[key]) for r in rows) / n, 3)
        for key in ("hit", "recall_at_k", "mrr", "cited", "keywords", "faithful")
    }


def main() -> None:
    llm = OfflineLLM()
    tfidf_retriever = Retriever(docs_dir=DEFAULT_DOCS_DIR, use_vector_store=False)
    tfidf_retriever.index_exceptions(SAMPLE_RESOLVED_EXCEPTIONS)
    all_questions = GOLDEN_AP_QUESTIONS + GOLDEN_EXCEPTION_QUESTIONS

    report: dict[str, Any] = {
        "questions": len(all_questions),
        "docs_questions": len(GOLDEN_AP_QUESTIONS),
        "exception_questions": len(GOLDEN_EXCEPTION_QUESTIONS),
        "bm25_tfidf": {
            "docs_only": run_evals(
                Retriever(docs_dir=DEFAULT_DOCS_DIR, use_vector_store=False),
                llm,
                GOLDEN_AP_QUESTIONS,
                k=3,
            ),
            "docs_plus_exceptions": run_evals(tfidf_retriever, llm, all_questions, k=3),
        },
    }

    from recon_ml.llm.vector_store import create_vector_store

    store = create_vector_store()
    if store is not None:
        chroma_retriever = Retriever(docs_dir=DEFAULT_DOCS_DIR, vector_store=store)
        chroma_retriever.index_exceptions(SAMPLE_RESOLVED_EXCEPTIONS)
        if chroma_retriever.using_vector_store:
            report["bm25_chromadb"] = {
                "docs_only": run_evals(
                    Retriever(docs_dir=DEFAULT_DOCS_DIR, vector_store=create_vector_store()),
                    llm,
                    GOLDEN_AP_QUESTIONS,
                    k=3,
                ),
                "docs_plus_exceptions": run_evals(chroma_retriever, llm, all_questions, k=3),
            }
        else:
            report["bm25_chromadb"] = "skipped (vector store initialization fell back)"
    else:
        report["bm25_chromadb"] = "skipped (chromadb or sentence-transformers not installed)"

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
