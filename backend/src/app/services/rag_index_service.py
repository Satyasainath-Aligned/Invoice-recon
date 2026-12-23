"""Embedding index over the synced ledger data, so the assistant can find the right records by meaning.

What gets indexed (each as a short natural-language document):
  vendor    one profile per vendor: volume, exposure, status mix, sources seen, open exception categories
  invoice   one per invoice, with its vendor, source, matched payments and open exceptions
  payment   one per bank payment, with the invoices it settles
  exception one per exception, including the clerk's resolution note (precedents for similar cases)
  source    one digest per data source (nyc_hpd, montgomery_md, ...): what that feed brought and how it behaves
  sync      one per sync / ingest event from the audit trail
  run       one per reconciliation run
  overview  one portfolio summary comparing all sources

Design points that keep this generic as data accumulates over time and across sources:
  * Builders are a registry of small functions, so a new data kind is one function, not a pipeline change.
  * Incremental: every document carries a content hash. A re-index embeds only new or changed text and
    deletes rows whose source record disappeared, so cost scales with what the latest sync changed.
  * Embeddings are stored in the database tagged with the embedder name; changing the embedder re-embeds.
  * Freshness is cheap: a ledger fingerprint (counts + newest timestamps) decides whether to re-index.
  * Text is PII-redacted before it is stored or embedded, and numbers in documents are descriptive only:
    exact counts and totals still come from the deterministic SQL tools.
"""
from __future__ import annotations

import hashlib
import logging
import os
import threading
import time
from array import array
from collections.abc import Callable, Iterable
from datetime import datetime, timezone
from typing import Any

from app.core.ml_bridge import ensure_ml_on_path
from app.repositories.rag_repo import RagRepository

ensure_ml_on_path()
from recon_ml.llm.data_search import DataDoc, DataHit, DataRetriever  # noqa: E402
from recon_ml.llm.embeddings import Embedder, get_embedder  # noqa: E402
from recon_ml.llm.guardrails import redact_pii  # noqa: E402

logger = logging.getLogger("app.rag")

KINDS = ("vendor", "invoice", "payment", "exception", "source", "sync", "run", "overview")
EMBED_BATCH = 128


def _money(value: Any) -> str:
    try:
        return f"{float(value):,.2f}"
    except (TypeError, ValueError):
        return "0.00"


def _clip(text: Any, n: int = 280) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


_SOURCE_INFO: dict[str, dict[str, str]] | None = None


def _source_info(origin: str) -> dict[str, str]:
    """Label/description of a registered data source (cached); unknown origins get a generic label."""
    global _SOURCE_INFO
    if _SOURCE_INFO is None:
        try:
            from app.services.sources import list_sources

            _SOURCE_INFO = {s["id"]: s for s in list_sources()}
        except Exception:  # the registry is optional context, never a hard dependency of indexing
            _SOURCE_INFO = {}
    return _SOURCE_INFO.get(origin, {})


def _pretty_source(origin: str) -> str:
    label = _source_info(origin).get("label")
    return f"{origin} ({label})" if label else f"{origin} ({origin.replace('_', ' ')})"


def _pack(vec: list[float]) -> bytes:
    return array("f", vec).tobytes()


def _unpack(blob: bytes) -> list[float]:
    arr = array("f")
    arr.frombytes(blob)
    return list(arr)


# ---------------------------------------------------------------------- document builders

Builder = Callable[[RagRepository, int], Iterable[DataDoc]]
_BUILDERS: list[Builder] = []


def register_builder(builder: Builder) -> Builder:
    """Add a document builder. Call at import time; order does not matter."""
    _BUILDERS.append(builder)
    return builder


@register_builder
def _vendors(repo: RagRepository, cap: int) -> Iterable[DataDoc]:
    for v in repo.vendor_profiles(cap):
        parts = [
            f"Vendor '{v['name']}' (vendor id {v['vendor_id']}).",
            f"{v['invoice_count']} invoice(s) totalling {_money(v['total_amount'])}, average {_money(v['avg_amount'])}.",
            f"Status counts: matched={v['matched_count'] or 0}, open={v['open_count'] or 0}, exception={v['exception_count'] or 0}.",
        ]
        if v["first_due"]:
            parts.append(f"Invoice due dates run {v['first_due']} to {v['last_due']}.")
        if v["origins"]:
            parts.append("Data sources: " + ", ".join(_pretty_source(o) for o in v["origins"]) + ".")
        if v["open_exception_categories"]:
            cats = ", ".join(f"{c} x{n}" for c, n in sorted(v["open_exception_categories"].items()))
            parts.append(f"Open exceptions by category: {cats}.")
        if v["do_not_contact"]:
            parts.append("This vendor is flagged Do Not Contact; no follow-ups may be sent.")
        yield DataDoc(f"vendor:{v['vendor_id']}", "vendor", " ".join(parts), {"vendor": v["name"]})


@register_builder
def _invoices(repo: RagRepository, cap: int) -> Iterable[DataDoc]:
    for r in repo.invoice_docs(cap):
        parts = [
            f"Invoice {r['invoice_id']} from vendor '{r['vendor']}': amount {_money(r['amount'])}, due {r['due_date']},"
            f" status {r['status']}, source {_pretty_source(r['origin'] or 'manual_upload')}.",
        ]
        if r["po_number"]:
            parts.append(f"PO {r['po_number']}.")
        if r["payments"]:
            parts.append("Settled by payment " + ", ".join(r["payments"]) + ".")
        else:
            parts.append("No payment linked yet.")
        if r["open_exceptions"]:
            parts.append("Open exceptions: " + ", ".join(r["open_exceptions"]) + ".")
        if r["notes"]:
            parts.append(f"Notes: {_clip(r['notes'])}")
        yield DataDoc(f"invoice:{r['invoice_id']}", "invoice", " ".join(parts), {"vendor": r["vendor"]})


@register_builder
def _payments(repo: RagRepository, cap: int) -> Iterable[DataDoc]:
    for r in repo.payment_docs(cap):
        linked = (
            "Settles invoice " + ", ".join(r["matched_invoices"]) + "."
            if r["matched_invoices"]
            else "Not matched to any invoice yet."
        )
        yield DataDoc(
            f"payment:{r['payment_id']}",
            "payment",
            f"Bank payment {r['payment_id']} from payer '{r['payer_name']}': {_money(r['amount_paid'])} paid on {r['paid_on']},"
            f" references invoice '{r['invoice_ref']}', file {r['source_file'] or 'manual upload'}. {linked}",
            {"payer": r["payer_name"]},
        )


# Plain-language meaning of each category, so a question phrased in everyday words finds the right kind of
# exception (a bare label like "value_mismatch" shares no vocabulary with "the amount paid is different").
_CATEGORY_GLOSS = {
    "missing_payment": "Meaning: the invoice is unpaid, no bank payment has been received for it yet.",
    "unknown_reference": "Meaning: a bank payment references an invoice that does not exist (orphan payment).",
    "reference_format": "Meaning: the payment reference is malformed or in the wrong format and could not be linked.",
    "value_mismatch": "Meaning: the amount paid differs from the amount invoiced (underpaid or overpaid).",
    "duplicate": "Meaning: the invoice was paid twice, a duplicate or repeated payment.",
    "name_mismatch": "Meaning: the payer name does not match the vendor name on the invoice.",
}


@register_builder
def _exceptions(repo: RagRepository, cap: int) -> Iterable[DataDoc]:
    for r in repo.exception_docs(cap):
        parts = [
            f"Exception #{r['exception_id']} ({r['category']}, {r['severity']} severity, status {r['status']}).",
            _CATEGORY_GLOSS.get(r["category"], ""),
            _clip(r["detail"], 320),
        ]
        parts = [p for p in parts if p]
        refs = [x for x in (f"invoice {r['invoice_id']}" if r["invoice_id"] else "", f"payment {r['payment_id']}" if r["payment_id"] else "") if x]
        if refs:
            parts.append("Involves " + " and ".join(refs) + ".")
        if r["vendor"]:
            parts.append(f"Vendor '{r['vendor']}'.")
        if r["resolution_note"]:
            parts.append(f"Resolution note: {_clip(r['resolution_note'])}")
        yield DataDoc(f"exception:{r['exception_id']}", "exception", " ".join(parts), {"category": r["category"]})


@register_builder
def _sources(repo: RagRepository, _cap: int) -> Iterable[DataDoc]:
    digests = repo.source_digests()
    if not digests:
        return
    sources, payment_files = digests[0]["sources"], digests[0]["payment_files"]
    for s in sources:
        total = max(1, int(s["invoice_count"]))
        rate = 100.0 * int(s["exception_count"] or 0) / total
        cats = ", ".join(f"{c} x{n}" for c, n in sorted(s["exception_categories"].items(), key=lambda p: -p[1])) or "none"
        yield DataDoc(
            f"source:{s['origin']}",
            "source",
            f"Data source {_pretty_source(s['origin'])}: {_clip(_source_info(s['origin']).get('description'), 220)} "
            f"{s['invoice_count']} invoices from {s['vendor_count']} vendor(s), "
            f"total {_money(s['total_amount'])}, average {_money(s['avg_amount'])}, largest {_money(s['max_amount'])}. "
            f"Status counts: matched={s['matched_count'] or 0}, open={s['open_count'] or 0}, exception={s['exception_count'] or 0} "
            f"({rate:.1f}% exception rate). Due dates {s['first_due']} to {s['last_due']}. "
            f"Last ingested {str(s['last_ingested'])[:19]}. Exception categories seen: {cats}.",
            {"origin": s["origin"]},
        )
    if sources:
        ranked = sorted(sources, key=lambda s: -int(s["invoice_count"]))
        files = ", ".join(f"{k} x{v}" for k, v in sorted(payment_files.items(), key=lambda p: -p[1])[:8])
        yield DataDoc(
            "overview:portfolio",
            "overview",
            f"Portfolio overview across {len(sources)} data source(s): "
            + "; ".join(
                f"{s['origin']} has {s['invoice_count']} invoices worth {_money(s['total_amount'])} "
                f"({s['exception_count'] or 0} in exception)"
                for s in ranked
            )
            + f". Bank payment files: {files or 'none'}.",
        )


@register_builder
def _syncs(repo: RagRepository, _cap: int) -> Iterable[DataDoc]:
    for e in repo.sync_events(40):
        yield DataDoc(
            f"sync:{e['log_id']}",
            "sync",
            f"Sync/ingest event #{e['log_id']} ({e['action']}) at {str(e['created_at'])[:19]}: {_clip(e['summary'], 400)}",
        )


@register_builder
def _runs(repo: RagRepository, _cap: int) -> Iterable[DataDoc]:
    for r in repo.recon_runs(20):
        yield DataDoc(
            f"run:{r['run_id']}",
            "run",
            f"Reconciliation run #{r['run_id']} ({r['status']}) started {str(r['started_at'])[:19]}: "
            f"{r['total_invoices']} invoices and {r['total_payments']} payments considered, "
            f"{r['matched_count']} matched, {r['exception_count']} exceptions raised.",
        )


# ---------------------------------------------------------------------- the service


class RagIndexService:
    """Builds, refreshes and queries the embedded data corpus. Thread-safe; never raises on search."""

    def __init__(
        self,
        repo: RagRepository,
        embedder: Embedder | None = None,
        *,
        min_refresh_seconds: float | None = None,
        max_rows_per_kind: int | None = None,
    ):
        self.repo = repo
        self._embedder = embedder
        self.min_refresh_seconds = (
            min_refresh_seconds if min_refresh_seconds is not None else float(os.environ.get("RAG_MIN_REFRESH_SECONDS", "20"))
        )
        self.max_rows = max_rows_per_kind if max_rows_per_kind is not None else int(os.environ.get("RAG_MAX_ROWS_PER_KIND", "20000"))
        self._lock = threading.Lock()
        self._retriever: DataRetriever | None = None
        self._fingerprint: tuple[Any, ...] | None = None
        self._last_attempt = 0.0
        self._last_result: dict[str, Any] | None = None
        self._last_error: str | None = None
        self._embedder_error: str | None = None
        self._chroma: Any = None
        self._chroma_for: str | None = None
        self._vector_error: str | None = None

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            try:
                self._embedder = get_embedder()
            except Exception as exc:  # misconfigured provider: keep the assistant working on the offline embedder
                from recon_ml.llm.embeddings import HashingEmbedder

                self._embedder_error = f"{type(exc).__name__}: {exc}"[:300]
                logger.warning("embedding provider unavailable, using offline hashing embedder: %s", self._embedder_error)
                self._embedder = HashingEmbedder()
        return self._embedder

    # ------------------------------------------------------------ indexing

    def build_documents(self) -> list[DataDoc]:
        docs: dict[str, DataDoc] = {}
        for builder in _BUILDERS:
            for doc in builder(self.repo, self.max_rows):
                clean, _kinds = redact_pii(doc.text)
                docs[doc.key] = DataDoc(doc.key, doc.kind, clean, doc.meta)
        return list(docs.values())

    def sync(self, *, full: bool = False) -> dict[str, Any]:
        """Bring the stored corpus in line with the ledger. Embeds only new/changed documents unless `full`."""
        started = time.monotonic()
        with self._lock:
            embedder = self.embedder
            vector_index = self._vector_index(embedder)
            if full and vector_index is not None:
                try:
                    vector_index.reset()
                except Exception as exc:
                    self._vector_error = f"{type(exc).__name__}: {exc}"[:300]
            docs = self.build_documents()
            stored = self.repo.stored_hashes()
            fingerprint = self.repo.fingerprint()

            def digest(text: str) -> str:
                return hashlib.sha256(text.encode("utf-8")).hexdigest()

            pending = [d for d in docs if full or stored.get(d.key) != (digest(d.text), embedder.name)]
            for start in range(0, len(pending), EMBED_BATCH):
                batch = pending[start:start + EMBED_BATCH]
                vectors = embedder.embed([d.text for d in batch])
                self.repo.upsert_documents(
                    [
                        {
                            "doc_key": d.key,
                            "kind": d.kind,
                            "text": d.text,
                            "content_hash": digest(d.text),
                            "embedding": _pack(vec),
                            "embedder": embedder.name,
                        }
                        for d, vec in zip(batch, vectors)
                    ]
                )
                if vector_index is not None:
                    try:
                        vector_index.upsert([d.key for d in batch], [d.kind for d in batch], vectors)
                    except Exception as exc:  # the table has the vectors; _load_retriever reconciles Chroma
                        self._vector_error = f"{type(exc).__name__}: {exc}"[:300]
                        logger.warning("chroma upsert failed: %s", self._vector_error)
            keep = {d.key for d in docs}
            gone = [k for k in stored if k not in keep]
            removed = self.repo.delete_documents(gone)
            if vector_index is not None and gone:
                try:
                    vector_index.delete(gone)
                except Exception as exc:
                    self._vector_error = f"{type(exc).__name__}: {exc}"[:300]
            added = sum(1 for d in pending if d.key not in stored)
            result = {
                "documents": len(docs),
                "embedded": len(pending),
                "added": added,
                "updated": len(pending) - added,
                "removed": removed,
                "embedder": embedder.name,
                "full": full,
                "seconds": round(time.monotonic() - started, 3),
                "finished_at": datetime.now(timezone.utc).isoformat(),
            }
            self._load_retriever(embedder)
            self._fingerprint = fingerprint
            self._last_result = result
            self._last_error = None
            logger.info("RAG index synced", extra=result)
            return result

    def _vector_index(self, embedder: Embedder) -> Any:
        """The Chroma index for this embedder, or None (RAG_VECTOR_STORE=database, chromadb missing, or it failed)."""
        if os.environ.get("RAG_VECTOR_STORE", "chroma").strip().lower() != "chroma":
            return None
        if self._chroma is not None and self._chroma_for == embedder.name:
            return self._chroma
        try:
            from recon_ml.llm.data_vectors import ChromaDataIndex, is_chroma_available

            if not is_chroma_available():
                return None
            self._chroma = ChromaDataIndex(embedder.name, os.environ.get("RAG_CHROMA_DIR") or None)
            self._chroma_for = embedder.name
            self._vector_error = None
        except Exception as exc:  # fall back to the in-memory matrix rather than losing search
            self._vector_error = f"{type(exc).__name__}: {exc}"[:300]
            logger.warning("chroma unavailable, using in-memory vectors: %s", self._vector_error)
            self._chroma = None
        return self._chroma

    def _reconcile_chroma(self, index: Any, rows: list[dict[str, Any]]) -> None:
        """Make Chroma hold exactly the documents in the table (first run, restored DB, wiped chroma dir)."""
        want = {r["doc_key"] for r in rows}
        have = index.ids()
        extra = have - want
        if extra:
            index.delete(sorted(extra))
        missing = [r for r in rows if r["doc_key"] not in have]
        if missing:
            index.upsert(
                [r["doc_key"] for r in missing],
                [r["kind"] for r in missing],
                [_unpack(r["embedding"]) for r in missing],
            )
            logger.info("chroma backfilled %d documents (removed %d stale)", len(missing), len(extra))

    def _load_retriever(self, embedder: Embedder) -> None:
        rows = self.repo.load_documents(embedder.name)
        docs = [DataDoc(r["doc_key"], r["kind"], r["text"]) for r in rows]
        index = self._vector_index(embedder)
        if index is not None:
            try:
                self._reconcile_chroma(index, rows)
                self._retriever = DataRetriever(docs, None, embedder, dense_backend=index)
                return
            except Exception as exc:
                self._vector_error = f"{type(exc).__name__}: {exc}"[:300]
                logger.warning("chroma reconcile failed, using in-memory vectors: %s", self._vector_error)
        try:  # straight into one float32 matrix: no per-document Python float lists (gigabytes at scale)
            import numpy as np

            vectors: Any = (
                np.vstack([np.frombuffer(r["embedding"], dtype="float32") for r in rows])
                if rows
                else np.zeros((0, embedder.dim), dtype="float32")
            )
        except ImportError:
            vectors = [_unpack(r["embedding"]) for r in rows]
        self._retriever = DataRetriever(docs, vectors, embedder)

    def ensure_fresh(self, *, force: bool = False) -> None:
        """Re-index when the ledger changed since the last build. Cheap when nothing changed; never raises."""
        try:
            if not force and self._retriever is not None and time.monotonic() - self._last_attempt < self.min_refresh_seconds:
                return
            if self._lock.locked():
                return  # another thread is indexing right now; serve the current index
            self._last_attempt = time.monotonic()
            if self._retriever is None:
                self._load_retriever(self.embedder)
            current = self.repo.fingerprint()
            if force or current != self._fingerprint or len(self._retriever or []) == 0:
                self.sync()
        except Exception as exc:  # keep answering from the last good index
            self._last_error = str(exc)[:300]
            logger.warning("RAG refresh failed: %s", self._last_error)

    # ------------------------------------------------------------ querying

    def search(self, query: str, k: int = 5, kinds: Iterable[str] | None = None) -> list[DataHit]:
        self.ensure_fresh()
        retriever = self._retriever
        if retriever is None:
            return []
        wanted = {x for x in (kinds or []) if x in KINDS} or None
        return retriever.search(query, k=k, kinds=wanted)

    def rank_vendors(self, metric: str, limit: int = 5, origin: str | None = None) -> list[dict[str, Any]]:
        return self.repo.rank_vendors(metric, limit, origin)

    def source_summary(self) -> list[dict[str, Any]]:
        """Exact per-source numbers straight from SQL (never from retrieved prose): what each feed brought in."""
        digests = self.repo.source_digests()
        out: list[dict[str, Any]] = []
        for s in digests[0]["sources"] if digests else []:
            total = s["invoice_count"] or 0
            info = _source_info(s["origin"])
            out.append(
                {
                    "id": f"source:{s['origin']}",
                    "source": s["origin"],
                    "label": info.get("label") or s["origin"],
                    "invoices": total,
                    "vendors": s["vendor_count"],
                    "total_amount": round(float(s["total_amount"] or 0), 2),
                    "matched": s["matched_count"] or 0,
                    "open": s["open_count"] or 0,
                    "in_exception": s["exception_count"] or 0,
                    "exception_rate_pct": round(100.0 * (s["exception_count"] or 0) / total, 1) if total else 0.0,
                    "last_ingested": str(s["last_ingested"])[:19],
                }
            )
        return out

    def status(self) -> dict[str, Any]:
        stats = self.repo.stats()
        current = self.repo.fingerprint()
        return {
            "embedder": self.embedder.name,
            "semantic": self.embedder.name.startswith("openai:"),
            "documents": stats["documents"],
            "by_kind": stats["by_kind"],
            "by_embedder": stats["by_embedder"],
            "last_indexed_at": stats["last_indexed_at"],
            "stale": self._fingerprint is None or current != self._fingerprint,
            "in_memory_documents": len(self._retriever) if self._retriever else 0,
            "last_result": self._last_result,
            "last_error": self._last_error,
            "embedder_warning": self._embedder_error,
            "vector_store": "chroma" if self._chroma is not None else "database",
            "chroma_documents": self._chroma.count() if self._chroma is not None else None,
            "vector_store_warning": self._vector_error,
        }
