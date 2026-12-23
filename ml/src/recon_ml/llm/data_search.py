"""Hybrid retrieval over the *synced data* (vendors, invoices, payments, exceptions, sources, sync runs).

Three rankings are fused with reciprocal-rank fusion:
  1. dense   : cosine similarity between the query embedding and each stored document embedding
  2. keyword : BM25 over the same text (catches exact words the embedding blurs)
  3. exact   : documents that literally contain an ID mentioned in the question (INV-123, P-45, ...)

The retriever is generic: it knows nothing about invoices or vendors, only about documents
``(key, kind, text, vector)``. New data kinds only need a new document builder upstream.
"""
from __future__ import annotations

import heapq
import logging
import math
import re
from array import array
from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from recon_ml.llm.client import WORD, words
from recon_ml.llm.embeddings import Embedder

logger = logging.getLogger(__name__)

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
_TITLE = re.compile(r"^Vendor '([^']+)'")
_RECENT = re.compile(r"\b(latest|last|most recent|recent|newest|just now)\b")


RECENT_WEIGHTS = (3.0, 2.0, 1.5)  # newest, second newest, third newest (per kind)


def _recency_weights(recent: list[tuple[str, float]], by_key: dict[str, Any]) -> dict[str, float]:
    """Boost per key for `recent` (listed newest-first within each kind): decisive for the newest, fading after."""
    seen: dict[str, int] = {}
    weights: dict[str, float] = {}
    for key, _score in recent:
        kind = by_key[key].kind
        rank = seen.get(kind, 0)
        seen[kind] = rank + 1
        if rank < len(RECENT_WEIGHTS):
            weights[key] = RECENT_WEIGHTS[rank]
    return weights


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


class _Bm25:
    """Inverted-index BM25: a query only walks the posting lists of its own terms (no full scan, compact arrays)."""

    SKIP_DF = 0.3  # terms present in over 30% of the documents carry no signal and dominate the cost

    def __init__(self, texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.n = len(texts)
        self.lengths = array("I")
        self._docs: dict[str, array] = {}
        self._tfs: dict[str, array] = {}
        for i, text in enumerate(texts):
            ws = words(text)
            self.lengths.append(len(ws))
            for w, c in Counter(ws).items():
                self._docs.setdefault(w, array("I")).append(i)
                self._tfs.setdefault(w, array("I")).append(c)
        self.avg = (sum(self.lengths) / self.n) if self.n else 1.0
        self.idf = {w: math.log(1 + (self.n - len(d) + 0.5) / (len(d) + 0.5)) for w, d in self._docs.items()}

    def search(self, query: str, k: int, accept: Any = None) -> list[tuple[int, float]]:
        terms = [t for t in set(words(query)) if t in self._docs]
        informative = [t for t in terms if len(self._docs[t]) <= self.SKIP_DF * self.n]
        scores: dict[int, float] = {}
        for t in informative or terms:
            idf = self.idf[t]
            for i, tf in zip(self._docs[t], self._tfs[t]):
                if accept is not None and not accept(i):
                    continue
                norm = tf + self.k1 * (1 - self.b + self.b * self.lengths[i] / self.avg)
                scores[i] = scores.get(i, 0.0) + idf * tf * (self.k1 + 1) / norm
        return heapq.nlargest(k, scores.items(), key=lambda p: (p[1], -p[0]))


def _norm_name(text: str) -> str:
    return " ".join(WORD.findall(text.lower()))


class DataRetriever:
    """Immutable in-memory index built from stored documents + their vectors.

    Query cost is independent of how many *irrelevant* documents exist: BM25 walks posting lists, IDs and entity
    names are dictionary lookups, and (with numpy) dense search is one matrix-vector product plus a top-k partition.
    """

    def __init__(
        self,
        docs: list[DataDoc],
        vectors: list[list[float]] | None,
        embedder: Embedder,
        dense_backend: Any = None,
    ):
        """`dense_backend` (anything with `query(vector, kinds, k)`, e.g. ChromaDataIndex) replaces the in-memory
        vectors: pass `vectors=None` with it. Without a backend the vectors are searched in memory."""
        if dense_backend is None and (vectors is None or len(docs) != len(vectors)):
            raise ValueError("docs and vectors must have the same length")
        self.docs = docs
        self._backend = dense_backend
        self.by_key = {d.key: d for d in docs}
        self.embedder = embedder
        self.keys = [d.key for d in docs]

        self._kind_code: dict[str, int] = {}
        self._codes = array("B")
        for d in docs:
            self._codes.append(self._kind_code.setdefault(d.kind, len(self._kind_code)))
        self._bm25 = _Bm25([d.text for d in docs]) if docs else None

        # literal IDs mentioned inside documents (INV-123, P-45 ...) and document keys by their ID suffix
        self._id_docs: dict[str, list[int]] = {}
        self._key_suffix: dict[str, list[int]] = {}
        # entity names (vendor profiles) so "tell me about acme supplies" lands on the vendor, not its invoices
        self._titles: dict[str, list[int]] = {}
        for i, d in enumerate(docs):
            for token in {m.lower() for m in _ID.findall(d.text)}:
                self._id_docs.setdefault(token, []).append(i)
            self._key_suffix.setdefault(d.key.split(":", 1)[-1].lower(), []).append(i)
            m = _TITLE.match(d.text) if d.kind == "vendor" else None
            if m and len(m.group(1)) >= 4:
                self._titles.setdefault(_norm_name(m.group(1)), []).append(i)
        self._max_title_words = max((t.count(" ") + 1 for t in self._titles), default=1)
        # newest sync/run per kind, from the monotonically increasing numeric id in the key ("sync:43")
        newest: dict[str, list[tuple[int, str]]] = {}
        for d in docs:
            n = _num(d.key) if d.kind in ("sync", "run") else None
            if n is not None:
                newest.setdefault(d.kind, []).append((n, d.key))
        self._latest: dict[str, list[str]] = {
            kind: [key for _n, key in sorted(items, reverse=True)[:3]] for kind, items in newest.items()
        }

        self._matrix = None
        self._vectors = None
        if dense_backend is not None:
            pass
        elif _np is not None and len(vectors):
            self._matrix = _np.asarray(vectors, dtype="float32")
            self._codes_np = _np.frombuffer(self._codes, dtype="uint8")
        else:
            self._vectors = vectors

    def __len__(self) -> int:
        return len(self.docs)

    def kinds(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for d in self.docs:
            counts[d.kind] = counts.get(d.kind, 0) + 1
        return counts

    # ------------------------------------------------------------------ building blocks

    def _codes_of(self, kinds: set[str] | None) -> set[int] | None:
        return None if kinds is None else {self._kind_code[k] for k in kinds if k in self._kind_code}

    def _dense(self, query_vec: list[float], codes: set[int] | None, k: int) -> list[tuple[str, float]]:
        if k <= 0:
            return []
        if self._backend is not None:
            kinds = None if codes is None else {name for name, code in self._kind_code.items() if code in codes}
            try:
                return self._backend.query(query_vec, kinds, k)
            except Exception:  # a vector store hiccup degrades to keyword/ID search instead of failing the question
                logger.warning("vector store query failed; continuing without dense results", exc_info=True)
                return []
        if self._matrix is not None:
            sims = self._matrix @ _np.asarray(query_vec, dtype="float32")
            if codes is not None:
                sims = _np.where(_np.isin(self._codes_np, list(codes)), sims, -1.0)
            n = min(k, len(sims))
            top = _np.argpartition(-sims, n - 1)[:n]
            top = top[_np.argsort(-sims[top], kind="stable")]
            return [(self.keys[int(i)], round(float(sims[i]), 4)) for i in top if sims[i] > 0]
        scored = (
            (i, sum(a * b for a, b in zip(v, query_vec)))
            for i, v in enumerate(self._vectors or [])
            if codes is None or self._codes[i] in codes
        )
        return [(self.keys[i], round(s, 4)) for i, s in heapq.nlargest(k, scored, key=lambda p: p[1]) if s > 0]

    def _keyword(self, query: str, codes: set[int] | None, k: int) -> list[tuple[str, float]]:
        if self._bm25 is None:
            return []
        accept = None if codes is None else (lambda i: self._codes[i] in codes)
        return [(self.keys[i], round(s, 4)) for i, s in self._bm25.search(query, k, accept) if s > 0]

    def _named(self, q_low: str, codes: set[int] | None, limit: int) -> list[tuple[str, float]]:
        toks = WORD.findall(q_low)
        out: list[tuple[str, float]] = []
        for size in range(min(self._max_title_words, len(toks)), 0, -1):
            for start in range(len(toks) - size + 1):
                for i in self._titles.get(" ".join(toks[start:start + size]), ()):
                    if codes is None or self._codes[i] in codes:
                        out.append((self.keys[i], 1.0))
        return list(dict.fromkeys(out))[:limit]

    def search(self, query: str, k: int = 5, kinds: set[str] | None = None, pool: int = 30) -> list[DataHit]:
        if not self.docs or not query.strip():
            return []
        codes = self._codes_of(kinds)
        if codes is not None and not codes:
            return []

        q_low = query.lower()
        boost = intent_kinds(query)
        boost_codes = self._codes_of(boost & set(self._kind_code) if kinds is None else boost & kinds & set(self._kind_code))

        query_vec: list[float] | None
        try:
            query_vec = self.embedder.embed([query])[0]
            dense = self._dense(query_vec, codes, pool)
        except Exception:  # an unreachable embedding API must never take the assistant down
            query_vec, dense = None, []
        keyword = self._keyword(query, codes, pool)

        # Candidates from the kinds the question is about get their own rankings, so a handful of source/vendor
        # documents can compete even when millions of invoice documents would otherwise fill the pool.
        intent_dense: list[tuple[str, float]] = []
        intent_keyword: list[tuple[str, float]] = []
        if boost_codes:
            if query_vec is not None:
                intent_dense = self._dense(query_vec, boost_codes, pool // 2)
            intent_keyword = self._keyword(query, boost_codes, pool // 2)

        ids = [m.lower() for m in _ID.findall(query)]
        exact: list[tuple[str, float]] = []
        keyhit: list[tuple[str, float]] = []  # the record a literal ID names outranks records that merely mention it
        for token in ids:
            for i in self._key_suffix.get(token, ()):
                if codes is None or self._codes[i] in codes:
                    keyhit.append((self.keys[i], 1.0))
            for i in self._id_docs.get(token, ())[:pool]:
                if codes is None or self._codes[i] in codes:
                    exact.append((self.keys[i], 1.0))
        exact, keyhit = list(dict.fromkeys(exact))[:pool], list(dict.fromkeys(keyhit))[:pool]

        named = self._named(q_low, codes, pool)
        recent: list[tuple[str, float]] = []
        if _RECENT.search(q_low):
            # the newest few syncs/runs when the question is about them (by words, or by the caller's kind filter)
            recent = [
                (key, 1.0)
                for kind, keys in self._latest.items()
                if (kind in boost or (kinds is not None and kind in kinds)) and (kinds is None or kind in kinds)
                for key in keys
            ]
        keyhit_keys, named_keys = ({key for key, _ in r} for r in (keyhit, named))
        # decisive, decaying boost: the newest record must beat look-alike older ones that tie on text
        recent_weight = _recency_weights(recent, self.by_key)

        fused = _rrf([r for r in (dense, keyword, exact, intent_dense, intent_keyword, named, recent, keyhit) if r])
        if boost or named or recent or keyhit:
            fused = sorted(
                (
                    (
                        key,
                        score
                        * (INTENT_BOOST if (self.by_key[key].kind in boost and not ids) else 1.0)  # an ID beats topical guesses
                        * (KEY_BOOST if key in keyhit_keys else 1.0)
                        * (NAME_BOOST if key in named_keys else 1.0)
                        * recent_weight.get(key, 1.0),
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


__all__ = ["DataDoc", "DataHit", "DataRetriever"]
