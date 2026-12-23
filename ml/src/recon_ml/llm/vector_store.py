"""Pluggable VectorStore interface and persistent ChromaDB adapter with safe fallback."""
from __future__ import annotations

import importlib.util
from abc import ABC, abstractmethod
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from recon_ml.llm.chunking import APP_ROOT, Chunk

DEFAULT_CHROMA_DIR = APP_ROOT / "database" / "chroma"
DEFAULT_COLLECTION = "reconflow_rag"
DEFAULT_EMBEDDING_MODEL = "all-MiniLM-L6-v2"


def is_chroma_available() -> bool:
    """Return True if the optional `chromadb` package is installed."""
    return importlib.util.find_spec("chromadb") is not None


def is_sentence_transformers_available() -> bool:
    """Return True if the optional `sentence_transformers` package is installed."""
    return importlib.util.find_spec("sentence_transformers") is not None


class Embedder(ABC):
    """Minimal embedding interface so local models or test doubles can be swapped cleanly."""

    @abstractmethod
    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        """Encode texts into L2-normalized dense vectors."""


class SentenceTransformerEmbedder(Embedder):
    """Lazy-loading local SentenceTransformer embedder (`all-MiniLM-L6-v2` by default)."""

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL):
        self.model_name = model_name
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def encode(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._load().encode(list(texts), normalize_embeddings=True)
        return [list(map(float, row)) for row in vectors]


class VectorStore(ABC):
    """Clean VectorStore seam so ChromaDB can be swapped for pgvector or another backend later."""

    @abstractmethod
    def upsert_chunks(self, chunks: Sequence[Chunk]) -> int:
        """Insert or update chunks in the vector index and return the upserted count."""

    @abstractmethod
    def search(self, query: str, k: int = 8) -> list[tuple[str, float]]:
        """Return up to `k` `(chunk_id, similarity_score)` pairs sorted best-first."""

    @abstractmethod
    def count(self) -> int:
        """Return the number of indexed chunks currently stored."""

    @abstractmethod
    def clear(self) -> None:
        """Remove all chunks from the vector store."""


class ChromaVectorStore(VectorStore):
    """Persistent ChromaDB-backed VectorStore storing vectors under `database/chroma/`."""

    def __init__(
        self,
        persist_dir: Path | str = DEFAULT_CHROMA_DIR,
        collection_name: str = DEFAULT_COLLECTION,
        embedder: Embedder | None = None,
        client: Any | None = None,
    ):
        self.persist_dir = Path(persist_dir)
        self.collection_name = collection_name
        self.embedder = embedder

        if client is not None:
            self._client = client
        else:
            import chromadb

            self.persist_dir.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(self.persist_dir))

        self._collection = self._get_or_create_collection()

    def _get_or_create_collection(self):
        return self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def _embed(self, texts: Sequence[str]) -> list[list[float]] | None:
        if self.embedder is None:
            return None
        return self.embedder.encode(texts)

    def upsert_chunks(self, chunks: Sequence[Chunk]) -> int:
        items = list(chunks)
        if not items:
            return 0
        ids = [c.id for c in items]
        documents = [c.text for c in items]
        metadatas = [{"doc": c.doc} for c in items]
        embeddings = self._embed(documents)
        kwargs: dict[str, Any] = {
            "ids": ids,
            "documents": documents,
            "metadatas": metadatas,
        }
        if embeddings is not None:
            kwargs["embeddings"] = embeddings
        self._collection.upsert(**kwargs)
        return len(items)

    def search(self, query: str, k: int = 8) -> list[tuple[str, float]]:
        total = self.count()
        if total == 0 or k <= 0 or not query.strip():
            return []
        n_results = min(k, total)
        query_embeddings = self._embed([query])
        kwargs: dict[str, Any] = {"n_results": n_results}
        if query_embeddings is not None:
            kwargs["query_embeddings"] = query_embeddings
        else:
            kwargs["query_texts"] = [query]

        res = self._collection.query(**kwargs)
        ids = (res.get("ids") or [[]])[0]
        distances = (res.get("distances") or [[]])[0]
        scored: list[tuple[str, float]] = []
        for idx, cid in enumerate(ids):
            dist = float(distances[idx]) if idx < len(distances) and distances[idx] is not None else 1.0
            sim = round(max(0.0, 1.0 - dist), 4)
            scored.append((str(cid), sim))
        return sorted(scored, key=lambda pair: (-pair[1], pair[0]))[:k]

    def count(self) -> int:
        return int(self._collection.count())

    def clear(self) -> None:
        try:
            self._client.delete_collection(name=self.collection_name)
            self._collection = self._get_or_create_collection()
        except Exception:
            existing = self._collection.get()
            ids = existing.get("ids") or []
            if ids:
                self._collection.delete(ids=ids)


def create_vector_store(
    persist_dir: Path | str = DEFAULT_CHROMA_DIR,
    collection_name: str = DEFAULT_COLLECTION,
    embedder: Embedder | None = None,
    embedding_model: str = DEFAULT_EMBEDDING_MODEL,
) -> VectorStore | None:
    """Build a persistent ChromaVectorStore when optional RAG dependencies are installed.

    Returns `None` when `chromadb` or `sentence_transformers` is missing (or cannot initialize),
    allowing `Retriever` to fall back cleanly to stdlib `BM25` + `TF-IDF cosine`.
    """
    if not is_chroma_available():
        return None
    if embedder is None:
        if not is_sentence_transformers_available():
            return None
        embedder = SentenceTransformerEmbedder(model_name=embedding_model)
    try:
        return ChromaVectorStore(
            persist_dir=persist_dir,
            collection_name=collection_name,
            embedder=embedder,
        )
    except Exception:
        return None
