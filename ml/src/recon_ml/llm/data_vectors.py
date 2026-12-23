"""ChromaDB dense index for the synced-data corpus (vendors, invoices, payments, exceptions, sources, syncs).

The relational table `rag_documents` stays the source of truth for document text and content hashes (so change
detection and rebuilds work on SQLite and PostgreSQL alike). This module only holds the vectors, keyed by document
key, in a persistent Chroma collection so dense search no longer needs every vector in application memory.

One collection per embedder name: switching embedding models never mixes vectors of different spaces.
"""
from __future__ import annotations

import importlib.util
import logging
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from recon_ml.llm.chunking import APP_ROOT

logger = logging.getLogger(__name__)

DEFAULT_DATA_CHROMA_DIR = APP_ROOT / "database" / "chroma"
COLLECTION_PREFIX = "reconflow_data"
WRITE_BATCH = 1000


def is_chroma_available() -> bool:
    return importlib.util.find_spec("chromadb") is not None


def collection_name_for(embedder_name: str) -> str:
    """Chroma names: 3-512 chars of [a-zA-Z0-9._-], starting and ending alphanumeric."""
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "-", embedder_name).strip("-._") or "default"
    return f"{COLLECTION_PREFIX}-{safe}"[:200]


class ChromaDataIndex:
    """Persistent cosine-distance vector index. Vectors are supplied by the caller (we never ask Chroma to embed)."""

    def __init__(self, embedder_name: str, persist_dir: Path | str | None = None, client: Any | None = None):
        if client is None:
            import chromadb

            path = Path(persist_dir) if persist_dir else DEFAULT_DATA_CHROMA_DIR
            path.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(path))
        self._client = client
        self.collection_name = collection_name_for(embedder_name)
        self._collection = client.get_or_create_collection(
            name=self.collection_name, metadata={"hnsw:space": "cosine"}
        )

    # ------------------------------------------------------------------ maintenance

    def count(self) -> int:
        return int(self._collection.count())

    def ids(self) -> set[str]:
        return set(self._collection.get(include=[]).get("ids") or [])

    def upsert(self, keys: Sequence[str], kinds: Sequence[str], vectors: Sequence[Sequence[float]]) -> None:
        for start in range(0, len(keys), WRITE_BATCH):
            end = start + WRITE_BATCH
            self._collection.upsert(
                ids=list(keys[start:end]),
                embeddings=[list(map(float, v)) for v in vectors[start:end]],
                metadatas=[{"kind": k} for k in kinds[start:end]],
            )

    def delete(self, keys: Sequence[str]) -> None:
        keys = list(keys)
        for start in range(0, len(keys), WRITE_BATCH):
            self._collection.delete(ids=keys[start:start + WRITE_BATCH])

    def reset(self) -> None:
        self._client.delete_collection(name=self.collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name, metadata={"hnsw:space": "cosine"}
        )

    # ------------------------------------------------------------------ search

    def query(self, vector: Sequence[float], kinds: set[str] | None, k: int) -> list[tuple[str, float]]:
        """Best `k` `(document key, cosine similarity)`, optionally restricted to document kinds."""
        total = self.count()
        if k <= 0 or total == 0:
            return []
        where = None if kinds is None else {"kind": {"$in": sorted(kinds)}}
        res = self._collection.query(
            query_embeddings=[list(map(float, vector))], n_results=min(k, total), where=where, include=["distances"]
        )
        ids = (res.get("ids") or [[]])[0]
        distances = (res.get("distances") or [[]])[0]
        out = []
        for key, dist in zip(ids, distances):
            sim = round(1.0 - float(dist), 4)
            if sim > 0:
                out.append((str(key), sim))
        return out
