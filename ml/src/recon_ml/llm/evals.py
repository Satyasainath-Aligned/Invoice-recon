"""Evaluation helpers for the RAG assistant (Module 20)."""
from __future__ import annotations

import json
from pathlib import Path

from recon_ml.llm.chunking import Chunk
from recon_ml.llm.client import words
from recon_ml.llm.rag import ask
from recon_ml.llm.search import Retriever


def load_golden(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def hit_rate(retriever: Retriever, golden: list[dict], k: int = 3) -> float:
    if not golden:
        return 0.0
    hits = sum(
        1 for item in golden
        if any(c.doc == item["doc"] for c in retriever.search(item["question"], k=k))
    )
    return round(hits / len(golden), 3)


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
        rows.append(
            {
                "hit": any(c.doc == item["doc"] for c in chunks),
                "cited": any(s.split("#")[0] == item["doc"] for s in answer.sources),
                "keywords": all(m.lower() in answer.answer.lower() for m in item.get("must", [])),
                "faithful": faithfulness(answer.answer, chunks),
            }
        )
    n = len(rows) or 1
    return {
        key: round(sum(float(r[key]) for r in rows) / n, 3)
        for key in ("hit", "cited", "keywords", "faithful")
    }
