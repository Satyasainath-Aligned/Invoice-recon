"""Tests for recursive docs chunking, PII-redacted exception chunks, VectorStore, and RAG evals."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.core.ml_bridge import ensure_ml_on_path

ensure_ml_on_path()
from recon_ml.llm.chunking import (
    DEFAULT_DOCS_DIR,
    Chunk,
    build_chunks,
    build_exception_chunks,
    docs_fingerprint,
    load_docs,
)
from recon_ml.llm.client import OfflineLLM
from recon_ml.llm.evals import (
    GOLDEN_AP_QUESTIONS,
    GOLDEN_EXCEPTION_QUESTIONS,
    SAMPLE_RESOLVED_EXCEPTIONS,
    mrr,
    recall_at_k,
    run_evals,
)
from recon_ml.llm.search import Retriever
from recon_ml.llm.vector_store import (
    ChromaVectorStore,
    Embedder,
    VectorStore,
    create_vector_store,
)


class _ToyEmbedder(Embedder):
    """Deterministic 3D embedder separating cloud/ops, exceptions, and policy topics."""

    def encode(self, texts):
        vecs = []
        for text in texts:
            low = text.lower()
            v0 = 1.0 if any(w in low for w in ("fargate", "rds", "aws", "cloud", "secrets")) else 0.05
            v1 = 1.0 if any(w in low for w in ("write-off", "wire", "fee", "tolerance", "mismatch")) else 0.05
            v2 = 1.0 if any(w in low for w in ("invoice", "contract", "quarantine")) else 0.05
            norm = (v0 * v0 + v1 * v1 + v2 * v2) ** 0.5
            vecs.append([v0 / norm, v1 / norm, v2 / norm])
        return vecs


class _FakeCollection:
    def __init__(self):
        self.rows: dict[str, dict[str, Any]] = {}

    def upsert(self, ids, documents, metadatas, embeddings=None):
        for idx, cid in enumerate(ids):
            self.rows[cid] = {
                "doc": documents[idx],
                "meta": metadatas[idx],
                "emb": embeddings[idx] if embeddings is not None else None,
            }

    def query(self, n_results, query_embeddings=None, query_texts=None):
        q = query_embeddings[0]
        scored = []
        for cid, row in self.rows.items():
            emb = row["emb"]
            cos = sum(a * b for a, b in zip(q, emb))
            dist = 1.0 - cos
            scored.append((dist, cid))
        scored.sort(key=lambda item: (item[0], item[1]))
        top = scored[:n_results]
        return {"ids": [[cid for _, cid in top]], "distances": [[d for d, _ in top]]}

    def count(self):
        return len(self.rows)

    def get(self):
        return {"ids": list(self.rows.keys())}

    def delete(self, ids):
        for cid in ids:
            self.rows.pop(cid, None)


class _FakeChromaClient:
    def __init__(self):
        self.collections: dict[str, _FakeCollection] = {}

    def get_or_create_collection(self, name, metadata=None):
        return self.collections.setdefault(name, _FakeCollection())

    def delete_collection(self, name):
        self.collections.pop(name, None)


def test_recursive_docs_chunking_and_fingerprint(tmp_path: Path):
    (tmp_path / "top.md").write_text("# Top\n\n## Intro\nTop level overview.\n", encoding="utf-8")
    nested = tmp_path / "cloud"
    nested.mkdir()
    (nested / "environments.md").write_text(
        "# Cloud Env\n\n## Staging\nStaging runs on Amazon ECS Fargate.\n",
        encoding="utf-8",
    )

    loaded = load_docs(tmp_path)
    assert set(loaded) == {"top", "cloud-environments"}

    chunks = build_chunks(tmp_path)
    assert [c.id for c in chunks] == ["cloud-environments#1", "top#1"]

    fp_before = docs_fingerprint(tmp_path)
    retriever = Retriever(docs_dir=tmp_path, use_vector_store=False)
    assert retriever.search("Amazon ECS Fargate", k=1)[0].doc == "cloud-environments"

    # Modify nested doc while running and ensure fingerprint + retriever refresh.
    (nested / "runbook.md").write_text(
        "# Runbook\n\n## Alerts\nHighErrorRate pages the on-call engineer.\n",
        encoding="utf-8",
    )
    assert docs_fingerprint(tmp_path) != fp_before
    assert retriever.search("HighErrorRate pages on-call", k=1)[0].doc == "cloud-runbook"

    # Verify the repo's real nested docs are indexed recursively.
    repo_docs = load_docs(DEFAULT_DOCS_DIR)
    assert "cloud-environments" in repo_docs
    assert "observability-runbook" in repo_docs
    assert "problem-card" in repo_docs


def test_build_exception_chunks_filters_and_redacts_pii():
    rows = [
        {
            "exception_id": 10,
            "category": "value_mismatch",
            "status": "open",
            "detail": "Should not be indexed while still open",
            "resolution_note": "",
        },
        {
            "exception_id": 11,
            "category": "name_mismatch",
            "status": "under_review",
            "detail": "Still under review",
            "resolution_note": "",
        },
        {
            "exception_id": 12,
            "category": "value_mismatch",
            "status": "resolved",
            "invoice_id": "INV-2538661",
            "payment_id": "PAY-100",
            "detail": "Email ap@vendor.com or call +91 98765 43210; card 4111 1111 1111 1111; PAN ABCDE1234F",
            "resolution_note": "Approved intermediary bank fee write-off.",
        },
        {
            "exception_id": 13,
            "category": "duplicate",
            "status": "dismissed",
            "detail": "Duplicate batch upload",
            "resolution_note": "Dismissed duplicate entry.",
        },
    ]
    chunks = build_exception_chunks(rows)
    assert [c.id for c in chunks] == ["exc#12", "exc#13"]
    assert all(c.doc == "exc" for c in chunks)
    text_12 = chunks[0].text
    assert "ap@vendor.com" not in text_12
    assert "98765" not in text_12
    assert "4111" not in text_12
    assert "ABCDE1234F" not in text_12
    assert "[EMAIL]" in text_12
    assert "[PHONE]" in text_12
    assert "[CARD]" in text_12
    assert "[PAN]" in text_12
    assert "INV-2538661" in text_12


def test_chroma_vector_store_adapter_and_hybrid_rrf(tmp_path: Path):
    fake_client = _FakeChromaClient()
    store = ChromaVectorStore(
        persist_dir=tmp_path / "chroma",
        collection_name="test_rag",
        embedder=_ToyEmbedder(),
        client=fake_client,
    )
    chunks = [
        Chunk(id="cloud-environments#1", doc="cloud-environments", text="AWS Fargate ECS RDS secrets"),
        Chunk(id="exc#12", doc="exc", text="Bank wire fee write-off tolerance mismatch"),
        Chunk(id="data-contracts#1", doc="data-contracts", text="Invoice contract quarantine rules"),
    ]
    assert store.upsert_chunks(chunks) == 3
    assert store.count() == 3

    # Vector search works even when k > count.
    hits = store.search("secrets fargate", k=10)
    assert hits[0][0] == "cloud-environments#1"
    assert len(hits) == 3

    # Retriever integrates VectorStore + BM25 via RRF and indexes resolved exceptions.
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text("# Guide\n\n## Cloud\nAWS Fargate RDS.\n", encoding="utf-8")
    retriever = Retriever(docs_dir=tmp_path / "docs", vector_store=store)
    assert retriever.using_vector_store is True

    indexed_exc = retriever.index_exceptions(SAMPLE_RESOLVED_EXCEPTIONS)
    assert indexed_exc == 3
    exc_hits = retriever.search("INV-2538661 wire fee write-off", k=2)
    assert any(c.id == "exc#901" for c in exc_hits)

    store.clear()
    assert store.count() == 0


def test_retriever_falls_back_gracefully_when_vector_store_missing_or_broken(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr("recon_ml.llm.vector_store.is_chroma_available", lambda: False)
    assert create_vector_store(persist_dir=tmp_path / "chroma") is None

    class _BrokenStore(VectorStore):
        def upsert_chunks(self, chunks):
            raise RuntimeError("boom on upsert")

        def search(self, query, k=8):
            raise RuntimeError("boom on search")

        def count(self):
            return 0

        def clear(self):
            pass

    (tmp_path / "policy.md").write_text(
        "# Policy\n\n## Matching\nTolerance checks allow small bank wire fee differences.\n",
        encoding="utf-8",
    )
    retriever = Retriever(docs_dir=tmp_path, vector_store=_BrokenStore())
    assert retriever.using_vector_store is False
    assert retriever.search("bank wire fee tolerance", k=1)[0].doc == "policy"

    # Also test failure at query time after successful upsert.
    class _SearchFailsStore(_BrokenStore):
        def upsert_chunks(self, chunks):
            return len(chunks)

    retriever2 = Retriever(docs_dir=tmp_path, vector_store=_SearchFailsStore())
    assert retriever2.using_vector_store is True
    assert retriever2.search("bank wire fee tolerance", k=1)[0].doc == "policy"
    assert retriever2.using_vector_store is False


def test_golden_rag_eval_metrics_on_repo_docs():
    assert 20 <= len(GOLDEN_AP_QUESTIONS) <= 25
    retriever = Retriever(docs_dir=DEFAULT_DOCS_DIR, use_vector_store=False)
    retriever.index_exceptions(SAMPLE_RESOLVED_EXCEPTIONS)
    all_questions = GOLDEN_AP_QUESTIONS + GOLDEN_EXCEPTION_QUESTIONS

    assert recall_at_k(retriever, all_questions, k=3) >= 0.9
    assert mrr(retriever, all_questions, k=3) >= 0.9
    summary = run_evals(retriever, OfflineLLM(), all_questions, k=3)
    assert summary["recall_at_k"] >= 0.9
    assert summary["mrr"] >= 0.9
    assert summary["faithful"] >= 0.85
