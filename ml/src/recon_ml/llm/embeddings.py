"""Text embeddings for the assistant's data retrieval (RAG).

Two interchangeable embedders behind one tiny interface:

* ``HashingEmbedder`` (default): a dense, L2-normalised vector built with the hashing trick from word
  unigrams/bigrams, character n-grams (so typos and partial IDs still land close) and a small finance
  synonym lexicon (so "late", "overdue" and "past due" share dimensions). Deterministic, offline, no API key,
  no model download. It is lexical-plus rather than truly semantic, and says so in its ``name``.
* ``OpenAICompatibleEmbedder``: a real neural embedding model through any OpenAI-compatible
  ``/embeddings`` endpoint (OpenAI, Gemini's OpenAI-compatible API, Ollama, OpenRouter...). Opt in with
  ``EMBEDDING_PROVIDER=openai`` + ``EMBEDDING_MODEL``.

Vectors are always stored with the name of the embedder that made them, so switching embedders re-embeds
the corpus instead of mixing incompatible vector spaces.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
from typing import Protocol

from recon_ml.llm.client import STOP, WORD, _load_dotenv

DEFAULT_DIM = 384

# Canonical concepts: any token on the right also fires the concept token on the left.
_SYNONYMS: dict[str, tuple[str, ...]] = {
    "concept_late": ("late", "overdue", "pastdue", "delinquent", "delayed", "outstanding", "arrears"),
    "concept_unpaid": ("unpaid", "missing", "nopayment", "unsettled", "open", "pending", "nobody", "never", "yet"),
    "concept_mismatch": (
        "mismatch", "mismatched", "discrepancy", "differs", "differ", "differing", "difference", "diff", "variance",
        "short", "over", "wrong", "versus", "vs", "unequal", "disagree",
    ),
    "concept_duplicate": ("duplicate", "duplicated", "twice", "repeat", "repeated", "double", "dupe", "again"),
    "concept_orphan": ("orphan", "unknown", "unmatched", "unlinked", "stray", "unreferenced"),
    "concept_fix": ("resolved", "fixed", "corrected", "settled", "cleared", "closed", "dismissed"),
    "concept_vendor": ("vendor", "supplier", "payee", "counterparty", "contractor"),
    "concept_sync": ("sync", "synced", "ingest", "ingested", "feed", "import", "imported", "source", "dataset"),
    "concept_risk": ("risk", "risky", "high", "severe", "critical", "urgent", "exposure"),
    "concept_payment": ("payment", "paid", "deposit", "remittance", "check", "cheque", "transfer", "bank"),
}
_TOKEN_TO_CONCEPTS: dict[str, list[str]] = {}
for _concept, _tokens in _SYNONYMS.items():
    for _tok in _tokens:
        _TOKEN_TO_CONCEPTS.setdefault(_tok, []).append(_concept)

_TOKEN = re.compile(r"[a-z0-9][a-z0-9_.\-/]*[a-z0-9]|[a-z0-9]")


class Embedder(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _stem(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _bucket(feature: str, dim: int) -> tuple[int, float]:
    """Stable (process-independent) bucket index and sign for a feature string."""
    digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    return value % dim, 1.0 if (value >> 63) & 1 else -1.0


class HashingEmbedder:
    """Deterministic hashed bag of words/bigrams/char-grams/concepts; see module docstring."""

    def __init__(self, dim: int = DEFAULT_DIM):
        self.dim = dim
        self.name = f"hashing-v2-{dim}"

    def _features(self, text: str) -> dict[str, float]:
        lowered = text.lower()
        tokens = [t for t in _TOKEN.findall(lowered)]
        kept = [t for t in tokens if t not in STOP]
        words = [_stem(t) for t in kept]
        feats: dict[str, float] = {}

        def add(key: str, weight: float) -> None:
            feats[key] = feats.get(key, 0.0) + weight

        for raw, w in zip(kept, words):
            add(f"w:{w}", 1.0)
            # the lexicon lists surface forms, so look a token up both as written and stemmed
            for concept in dict.fromkeys(_TOKEN_TO_CONCEPTS.get(raw, []) + _TOKEN_TO_CONCEPTS.get(w, [])):
                add(f"k:{concept}", 1.4)
            # split ids/numbers like inv-2538952 or p-032 so partial references still overlap
            for part in re.split(r"[-_./]", w):
                if part and part != w:
                    add(f"p:{part}", 0.6)
            if len(w) >= 4:
                padded = f"#{w}#"
                for i in range(len(padded) - 2):
                    add(f"c:{padded[i:i + 3]}", 0.25)
        for a, b in zip(words, words[1:]):
            add(f"b:{a}_{b}", 0.8)
        return feats

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for feature, weight in self._features(text).items():
            idx, sign = _bucket(feature, self.dim)
            vec[idx] += sign * (1.0 + math.log(weight) if weight > 1.0 else weight)
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec] if norm else vec

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]


class OpenAICompatibleEmbedder:
    """Neural embeddings via an OpenAI-compatible ``/embeddings`` endpoint."""

    def __init__(self, model: str, base_url: str | None, batch_size: int = 64, timeout: float = 30.0, max_retries: int = 4):
        from openai import OpenAI

        if not model:
            raise RuntimeError("Set EMBEDDING_MODEL in .env for EMBEDDING_PROVIDER=openai")
        self.client = OpenAI(
            timeout=timeout,  # a stalled provider must not hang a request or a sync for the SDK default of 10 minutes
            max_retries=max_retries,  # 429/5xx are retried with backoff by the SDK
            base_url=base_url or None,
            api_key=(
                os.environ.get("EMBEDDING_API_KEY")
                or os.environ.get("OPENAI_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or "not-needed-locally"
            ),
        )
        self.model = model
        self.batch_size = batch_size
        self.name = f"openai:{model}"
        self.dim = 0  # learned from the first response

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = [t[:6000] or " " for t in texts[start:start + self.batch_size]]
            response = self.client.embeddings.create(model=self.model, input=batch)
            for item in sorted(response.data, key=lambda d: d.index):
                vec = list(item.embedding)
                norm = math.sqrt(sum(v * v for v in vec)) or 1.0
                out.append([v / norm for v in vec])
        if out:
            self.dim = len(out[0])
        return out


def get_embedder() -> Embedder:
    """Pick the embedder from the environment; anything unconfigured falls back to the offline one."""
    _load_dotenv()
    provider = os.environ.get("EMBEDDING_PROVIDER", "hashing").strip().lower()
    if provider == "openai":
        return OpenAICompatibleEmbedder(
            os.environ.get("EMBEDDING_MODEL", "").strip(),
            os.environ.get("EMBEDDING_BASE_URL", "").strip() or None,
        )
    return HashingEmbedder(int(os.environ.get("EMBEDDING_DIM", DEFAULT_DIM)))


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


# `words` is re-exported for callers that want the same tokenisation as the keyword index.
__all__ = [
    "DEFAULT_DIM",
    "Embedder",
    "HashingEmbedder",
    "OpenAICompatibleEmbedder",
    "cosine",
    "get_embedder",
    "WORD",
]
