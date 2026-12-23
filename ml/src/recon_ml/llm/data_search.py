"""Hybrid retrieval over the *synced data* (vendors, invoices, payments, exceptions, sources, sync runs).

Three rankings are fused with reciprocal-rank fusion:
  1. dense   : cosine similarity between the query embedding and each stored document embedding
  2. keyword : BM25 over the same text (catches exact words the embedding blurs)
  3. exact   : documents that literally contain an ID mentioned in the question (INV-123, P-45, ...)

The retriever is generic: it knows nothing about invoices or vendors, only about documents
``(key, kind, text, vector)``. New data kinds only need a new document builder upstream.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from recon_ml.llm.chunking import Chunk
from recon_ml.llm.embeddings import Embedder
from recon_ml.llm.search import KeywordIndex, hybrid

try:  # optional speed-up; the pure-Python path below is always available
    import numpy as _np
except ImportError:  # pragma: no cover - depends on the environment
    _np = None

_ID = re.compile(r"\b([A-Za-z]{1,4}-\d{2,})\b")

# What the user is asking *about* -> which document kinds are most likely to hold the answer.
# A soft prior (score x INTENT_BOOST), never a filter, so a wrong guess cannot hide the right record.
INTENT_KINDS: dict[str, tuple[str, ...]] = {
    "source": ("source", "overview", "sync"),
    "feed": ("source", "overview", "sync"),
    "dataset": ("source", "overview"),
    "sync": ("sync", "source", "overview"),
    "synced": ("sync", "source", "overview"),
    "brought": ("sync", "source"),
    "ingested": ("sync", "source"),
    "county": ("source",),
    "portfolio": ("overview", "source"),
    "compare": ("overview", "source"),
    "vendor": ("vendor",),
    "supplier": ("vendor",),
    "exception": ("exception",),
    "exceptions": ("exception",),
    "resolved": ("exception",),
    "resolve": ("exception",),
    "duplicate": ("exception",),
    "mismatch": ("exception",),
    "precedent": ("exception",),
    "payment": ("payment",),
    "payments": ("payment",),
    "payer": ("payment",),
    "invoice": ("invoice",),
    "invoices": ("invoice",),
    "run": ("run",),
    "reconciliation": ("run",),
}
INTENT_BOOST = 1.6
NAME_BOOST = 2.5
KEY_BOOST = 3.0
RECENT_BOOST = 2.0
_TITLE = re.compile(r"^Vendor '([^']+)'")
_RECENT = re.compile(r"\b(latest|last|most recent|recent|newest|just now)\b")


def _num(key: str) -> int | None:
    tail = key.rsplit(":", 1)[-1]
    return int(tail) if tail.isdigit() else None


def intent_kinds(query: str) -> set[str]:
    words = set(re.findall(r"[a-z]+", query.lower()))
    return {kind for w in words for kind in INTENT_KINDS.get(w, ())}


@dataclass(frozen=True)
class DataDoc:
    key: str
    kind: str
    text: str
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class DataHit:
    key: str
    kind: str
    text: str
    score: float
    meta: dict[str, Any] = field(default_factory=dict)


def _rrf(rankings: list[list[tuple[str, float]]], c: int = 60) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, (key, _score) in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (c + rank)
    return sorted(scores.items(), key=lambda p: (-p[1], p[0]))


class DataRetriever:
    """Immutable in-memory index built from stored documents + their vectors."""

    def __init__(self, docs: list[DataDoc], vectors: list[list[float]], embedder: Embedder):
        if len(docs) != len(vectors):
            raise ValueError("docs and vectors must have the same length")
        self.docs = docs
        self.by_key = {d.key: d for d in docs}
        self.embedder = embedder
        self.keys = [d.key for d in docs]
        self._keyword = KeywordIndex([Chunk(id=d.key, doc=d.kind, text=d.text) for d in docs]) if docs else None
        self._lower = [d.text.lower() for d in docs]
        # Entity names (vendor profiles) so "tell me about acme supplies" lands on the vendor, not its invoices.
        self._titles: dict[str, list[int]] = {}
        for i, d in enumerate(docs):
            m = _TITLE.match(d.text) if d.kind == "vendor" else None
            if m and len(m.group(1)) >= 4:
                self._titles.setdefault(m.group(1).lower(), []).append(i)
        # Newest sync/run per kind, from the monotonically increasing numeric id in the key ("sync:43").
        self._latest: dict[str, str] = {}
        for d in docs:
            if d.kind in ("sync", "run"):
                n = _num(d.key)
                if n is not None and (d.kind not in self._latest or n > (_num(self._latest[d.kind]) or -1)):
                    self._latest[d.kind] = d.key
        if _np is not None and vectors:
            self._matrix = _np.asarray(vectors, dtype="float32")
            self._vectors = None
        else:
            self._matrix = None
            self._vectors = vectors

    def __len__(self) -> int:
        return len(self.docs)

    def kinds(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for d in self.docs:
            counts[d.kind] = counts.get(d.kind, 0) + 1
        return counts

    def _dense(self, query_vec: list[float], allowed: set[int] | None, k: int) -> list[tuple[str, float]]:
        if self._matrix is not None:
            sims = self._matrix @ _np.asarray(query_vec, dtype="float32")
            order = _np.argsort(-sims)
            ranked = [(int(i), float(sims[i])) for i in order]
        else:
            ranked = sorted(
                ((i, sum(a * b for a, b in zip(v, query_vec))) for i, v in enumerate(self._vectors or [])),
                key=lambda p: -p[1],
            )
        out: list[tuple[str, float]] = []
        for i, sim in ranked:
            if allowed is not None and i not in allowed:
                continue
            if sim <= 0:
                break
            out.append((self.keys[i], round(sim, 4)))
            if len(out) >= k:
                break
        return out

    def search(self, query: str, k: int = 5, kinds: set[str] | None = None, pool: int = 30) -> list[DataHit]:
        if not self.docs or not query.strip():
            return []
        allowed = {i for i, d in enumerate(self.docs) if kinds is None or d.kind in kinds}
        if not allowed:
            return []

        boost = intent_kinds(query)
        intent_idx = {i for i in allowed if self.docs[i].kind in boost} if boost else set()

        query_vec: list[float] | None
        try:
            query_vec = self.embedder.embed([query])[0]
            dense = self._dense(query_vec, allowed if kinds else None, pool)
        except Exception:  # an unreachable embedding API must never take the assistant down
            query_vec, dense = None, []

        scored = self._keyword.search(query, len(self.docs)) if self._keyword else []
        keyword = [(cid, s) for cid, s in scored if s > 0 and (kinds is None or self.by_key[cid].kind in kinds)][:pool]

        # Candidates from the kinds the question is about get their own rankings, so a handful of source/vendor
        # documents can compete even when thousands of invoice documents would otherwise fill the pool.
        intent_dense: list[tuple[str, float]] = []
        intent_keyword: list[tuple[str, float]] = []
        if intent_idx:
            if query_vec is not None:
                intent_dense = self._dense(query_vec, intent_idx, pool // 2)
            intent_keyword = [
                (cid, s)
                for cid, s in scored
                if s > 0 and self.by_key[cid].kind in boost and (kinds is None or self.by_key[cid].kind in kinds)
            ][: pool // 2]

        exact: list[tuple[str, float]] = []
        ids = [m.lower() for m in _ID.findall(query)]
        if ids:
            for i in sorted(allowed):
                if any(token in self._lower[i] for token in ids):
                    exact.append((self.keys[i], 1.0))
                if len(exact) >= pool:
                    break

        q_low = query.lower()
        named = [
            (self.keys[i], 1.0)
            for title, idxs in self._titles.items()
            if title in q_low
            for i in idxs
            if i in allowed
        ][:pool]
        recent: list[tuple[str, float]] = []
        if _RECENT.search(q_low):
            # only when the question is about syncs/runs, and only kinds the caller allowed
            recent = [
                (k, 1.0)
                for kind, k in self._latest.items()
                if kind in boost and (kinds is None or kind in kinds)
            ]
        # The record a literal ID names outranks records that merely mention it (an exception about INV-001).
        keyhit = [
            (self.keys[i], 1.0)
            for i in sorted(allowed)
            if ids and self.keys[i].split(":", 1)[-1].lower() in ids
        ][:pool]
        keyhit_keys = {k for k, _ in keyhit}
        named_keys = {k for k, _ in named}
        recent_keys = {k for k, _ in recent}

        fused = _rrf([r for r in (dense, keyword, exact, intent_dense, intent_keyword, named, recent, keyhit) if r])
        if boost or named or recent or keyhit:
            fused = sorted(
                (
                    (
                        key,
                        score
                        * (INTENT_BOOST if (self.by_key[key].kind in boost and not ids) else 1.0)  # a literal ID beats topical guesses
                        * (KEY_BOOST if key in keyhit_keys else 1.0)
                        * (NAME_BOOST if key in named_keys else 1.0)
                        * (RECENT_BOOST if key in recent_keys else 1.0),
                    )
                    for key, score in fused
                ),
                key=lambda p: (-p[1], p[0]),
            )
        dense_scores = dict(dense)
        hits: list[DataHit] = []
        for key, score in fused[:k]:
            doc = self.by_key[key]
            hits.append(DataHit(key, doc.kind, doc.text, round(score, 4), {**doc.meta, "dense": dense_scores.get(key)}))
        return hits


__all__ = ["DataDoc", "DataHit", "DataRetriever", "hybrid"]
