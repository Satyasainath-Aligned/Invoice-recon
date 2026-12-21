"""Zero-dependency hybrid search: BM25 + TF-IDF cosine + RRF + rerank (Module 20).

Automatically rebuilds the index whenever Markdown docs are added, edited, or deleted.
"""
from __future__ import annotations

import math
import threading
from collections import Counter
from pathlib import Path

from recon_ml.llm.chunking import DEFAULT_DOCS_DIR, Chunk, build_chunks, docs_fingerprint
from recon_ml.llm.client import words


class KeywordIndex:
    """BM25 keyword ranking."""

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.ids = [c.id for c in chunks]
        self.docs = [Counter(words(c.text)) for c in chunks]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lengths) / len(self.lengths)) if self.lengths else 1.0
        df = Counter(w for d in self.docs for w in d)
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.k1, self.b = k1, b

    def search(self, query: str, k: int = 8) -> list[tuple[str, float]]:
        q = words(query)
        scores: list[tuple[str, float]] = []
        for cid, d, length in zip(self.ids, self.docs, self.lengths):
            s = sum(
                self.idf.get(w, 0.0)
                * d[w]
                * (self.k1 + 1)
                / (d[w] + self.k1 * (1 - self.b + self.b * length / self.avg))
                for w in q
                if w in d
            )
            scores.append((cid, round(s, 4)))
        return sorted(scores, key=lambda p: (-p[1], p[0]))[:k]


class TfIdfCosineIndex:
    """Pure-stdlib TF-IDF cosine vector index (no numpy/sklearn required at API boot)."""

    def __init__(self, chunks: list[Chunk]):
        self.ids = [c.id for c in chunks]
        docs = [Counter(words(c.text)) for c in chunks]
        n = len(docs)
        df = Counter(w for d in docs for w in d)
        self.idf = {w: math.log((n + 1) / (f + 1)) + 1.0 for w, f in df.items()}
        self.vectors = [self._normalise(self._tfidf(d)) for d in docs]

    def _tfidf(self, counts: Counter[str]) -> dict[str, float]:
        return {w: (1.0 + math.log(cnt)) * self.idf[w] for w, cnt in counts.items() if w in self.idf}

    @staticmethod
    def _normalise(vec: dict[str, float]) -> dict[str, float]:
        norm = math.sqrt(sum(v * v for v in vec.values()))
        if norm == 0.0:
            return {}
        return {k: v / norm for k, v in vec.items()}

    def search(self, query: str, k: int = 8) -> list[tuple[str, float]]:
        q_vec = self._normalise(self._tfidf(Counter(words(query))))
        scores: list[tuple[str, float]] = []
        for cid, d_vec in zip(self.ids, self.vectors):
            sim = sum(val * d_vec.get(term, 0.0) for term, val in q_vec.items())
            scores.append((cid, round(sim, 4)))
        return sorted(scores, key=lambda p: (-p[1], p[0]))[:k]


def hybrid(
    keyword: list[tuple[str, float]],
    vector: list[tuple[str, float]],
    k: int = 3,
    c: int = 60,
) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in (keyword, vector):
        for rank, (chunk_id, _) in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (c + rank)
    ranked = sorted(scores.items(), key=lambda p: (-p[1], p[0]))[:k]
    return [(chunk_id, round(score, 4)) for chunk_id, score in ranked]


def rerank(query: str, chunks: list[Chunk]) -> list[Chunk]:
    q = set(words(query))
    return sorted(chunks, key=lambda ch: -len(q & set(words(ch.text))))


class Retriever:
    """Thread-safe hybrid retriever that auto-refreshes when documentation files change."""

    def __init__(self, chunks: list[Chunk] | None = None, docs_dir: Path = DEFAULT_DOCS_DIR):
        self.docs_dir = docs_dir
        self._lock = threading.Lock()
        self._fingerprint: tuple[tuple[str, int, int], ...] | None = None
        if chunks is not None:
            self._set_chunks(chunks, None)
            self._auto_refresh = False
        else:
            self._auto_refresh = True
            self.refresh()

    def _set_chunks(self, chunks: list[Chunk], fp: tuple[tuple[str, int, int], ...] | None) -> None:
        self.by_id = {c.id: c for c in chunks}
        self.keyword = KeywordIndex(chunks)
        self.vector = TfIdfCosineIndex(chunks)
        self._fingerprint = fp

    def refresh(self) -> None:
        fp = docs_fingerprint(self.docs_dir)
        chunks = build_chunks(self.docs_dir)
        with self._lock:
            self._set_chunks(chunks, fp)

    def _ensure_fresh(self) -> None:
        if not self._auto_refresh:
            return
        fp = docs_fingerprint(self.docs_dir)
        if fp != self._fingerprint:
            self.refresh()

    def search(self, query: str, k: int = 3, pool: int = 8) -> list[Chunk]:
        self._ensure_fresh()
        if not self.by_id:
            return []
        fused = hybrid(self.keyword.search(query, pool), self.vector.search(query, pool), k=pool)
        return rerank(query, [self.by_id[cid] for cid, _ in fused if cid in self.by_id])[:k]
