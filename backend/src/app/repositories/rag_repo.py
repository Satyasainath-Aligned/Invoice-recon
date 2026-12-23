"""SQL access for the assistant's RAG corpus: ledger readers (what to index) and embedded-document storage."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import case, delete, func, insert, select, update
from sqlalchemy.engine import Engine

from app.db.schema import (
    audit_logs,
    exceptions,
    invoices,
    payments,
    rag_documents,
    reconciliation_matches,
    reconciliation_runs,
    vendors,
)

MANUAL_ORIGIN = "manual_upload"


def _s(value: Any) -> str | None:
    return None if value is None else str(value)


class RagRepository:
    """Reads the ledger into plain dicts for the indexer, and stores/loads embedded documents."""

    def __init__(self, engine: Engine):
        self.engine = engine

    # ------------------------------------------------------------------ change detection

    def fingerprint(self) -> tuple[Any, ...]:
        """Cheap summary that changes whenever synced/ledger data changes (no row scans)."""
        with self.engine.connect() as conn:
            inv = conn.execute(select(func.count(), func.max(invoices.c.updated_at), func.sum(invoices.c.amount))).one()
            pay = conn.execute(select(func.count(), func.max(payments.c.created_at), func.sum(payments.c.amount_paid))).one()
            exc = conn.execute(
                select(
                    func.count(),
                    func.max(exceptions.c.created_at),
                    func.max(exceptions.c.resolved_at),
                    func.sum(case((exceptions.c.status.in_(("open", "under_review")), 1), else_=0)),
                )
            ).one()
            ven = conn.execute(select(func.count(), func.sum(case((vendors.c.do_not_contact.is_(True), 1), else_=0)))).one()
            mat = conn.execute(select(func.count()).select_from(reconciliation_matches)).scalar_one()
            runs = conn.execute(select(func.max(reconciliation_runs.c.run_id))).scalar_one()
        return (
            inv[0], _s(inv[1]), _s(inv[2]), pay[0], _s(pay[1]), _s(pay[2]), exc[0], _s(exc[1]), _s(exc[2]), int(exc[3] or 0),
            ven[0], int(ven[1] or 0), mat, runs,
        )

    # ------------------------------------------------------------------ readers (what gets indexed)

    def vendor_profiles(self, limit: int) -> list[dict[str, Any]]:
        stmt = (
            select(
                vendors.c.vendor_id,
                vendors.c.name,
                vendors.c.do_not_contact,
                func.count(invoices.c.invoice_id).label("invoice_count"),
                func.coalesce(func.sum(invoices.c.amount), 0).label("total_amount"),
                func.coalesce(func.avg(invoices.c.amount), 0).label("avg_amount"),
                func.sum(case((invoices.c.status == "open", 1), else_=0)).label("open_count"),
                func.sum(case((invoices.c.status == "matched", 1), else_=0)).label("matched_count"),
                func.sum(case((invoices.c.status == "exception", 1), else_=0)).label("exception_count"),
                func.min(invoices.c.due_date).label("first_due"),
                func.max(invoices.c.due_date).label("last_due"),
            )
            .select_from(vendors.outerjoin(invoices, invoices.c.vendor_id == vendors.c.vendor_id))
            .group_by(vendors.c.vendor_id, vendors.c.name, vendors.c.do_not_contact)
            .order_by(vendors.c.vendor_id)
            .limit(limit)
        )
        origins: dict[int, set[str]] = {}
        categories: dict[int, dict[str, int]] = {}
        with self.engine.connect() as conn:
            rows = [dict(r) for r in conn.execute(stmt).mappings()]
            for vid, origin in conn.execute(
                select(invoices.c.vendor_id, func.coalesce(invoices.c.origin, MANUAL_ORIGIN)).distinct()
            ):
                origins.setdefault(vid, set()).add(origin)
            for vid, category, cnt in conn.execute(
                select(invoices.c.vendor_id, exceptions.c.category, func.count())
                .select_from(exceptions.join(invoices, invoices.c.invoice_id == exceptions.c.invoice_id))
                .where(exceptions.c.status.in_(("open", "under_review")))
                .group_by(invoices.c.vendor_id, exceptions.c.category)
            ):
                categories.setdefault(vid, {})[category] = int(cnt)
        for row in rows:
            row["origins"] = sorted(origins.get(row["vendor_id"], set()))
            row["open_exception_categories"] = categories.get(row["vendor_id"], {})
        return rows

    def invoice_docs(self, limit: int) -> list[dict[str, Any]]:
        stmt = (
            select(
                invoices.c.invoice_id,
                invoices.c.amount,
                invoices.c.due_date,
                invoices.c.status,
                invoices.c.notes,
                invoices.c.po_number,
                invoices.c.origin,
                vendors.c.name.label("vendor"),
            )
            .select_from(invoices.join(vendors, vendors.c.vendor_id == invoices.c.vendor_id))
            .order_by(invoices.c.invoice_id)
            .limit(limit)
        )
        with self.engine.connect() as conn:
            rows = [dict(r) for r in conn.execute(stmt).mappings()]
            paid: dict[str, list[str]] = {}
            for inv, pay in conn.execute(select(reconciliation_matches.c.invoice_id, reconciliation_matches.c.payment_id)):
                paid.setdefault(inv, []).append(pay)
            open_exc: dict[str, list[str]] = {}
            for inv, cat, sev in conn.execute(
                select(exceptions.c.invoice_id, exceptions.c.category, exceptions.c.severity).where(
                    exceptions.c.invoice_id.is_not(None), exceptions.c.status.in_(("open", "under_review"))
                )
            ):
                open_exc.setdefault(inv, []).append(f"{cat} ({sev})")
        for row in rows:
            row["payments"] = sorted(paid.get(row["invoice_id"], []))
            row["open_exceptions"] = open_exc.get(row["invoice_id"], [])
        return rows

    def payment_docs(self, limit: int) -> list[dict[str, Any]]:
        stmt = (
            select(
                payments.c.payment_id,
                payments.c.invoice_ref,
                payments.c.payer_name,
                payments.c.amount_paid,
                payments.c.paid_on,
                payments.c.source_file,
            )
            .order_by(payments.c.payment_id)
            .limit(limit)
        )
        with self.engine.connect() as conn:
            rows = [dict(r) for r in conn.execute(stmt).mappings()]
            linked: dict[str, list[str]] = {}
            for inv, pay in conn.execute(select(reconciliation_matches.c.invoice_id, reconciliation_matches.c.payment_id)):
                linked.setdefault(pay, []).append(inv)
        for row in rows:
            row["matched_invoices"] = sorted(linked.get(row["payment_id"], []))
        return rows

    def exception_docs(self, limit: int) -> list[dict[str, Any]]:
        stmt = (
            select(
                exceptions.c.exception_id,
                exceptions.c.category,
                exceptions.c.severity,
                exceptions.c.status,
                exceptions.c.invoice_id,
                exceptions.c.payment_id,
                exceptions.c.detail,
                exceptions.c.resolution_note,
                vendors.c.name.label("vendor"),
            )
            .select_from(
                exceptions.outerjoin(invoices, invoices.c.invoice_id == exceptions.c.invoice_id).outerjoin(
                    vendors, vendors.c.vendor_id == invoices.c.vendor_id
                )
            )
            .order_by(exceptions.c.exception_id)
            .limit(limit)
        )
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings()]

    def source_digests(self) -> list[dict[str, Any]]:
        """One digest row per data source (invoice origin), with its exception profile."""
        origin = func.coalesce(invoices.c.origin, MANUAL_ORIGIN)
        stmt = (
            select(
                origin.label("origin"),
                func.count().label("invoice_count"),
                func.coalesce(func.sum(invoices.c.amount), 0).label("total_amount"),
                func.coalesce(func.avg(invoices.c.amount), 0).label("avg_amount"),
                func.max(invoices.c.amount).label("max_amount"),
                func.sum(case((invoices.c.status == "open", 1), else_=0)).label("open_count"),
                func.sum(case((invoices.c.status == "matched", 1), else_=0)).label("matched_count"),
                func.sum(case((invoices.c.status == "exception", 1), else_=0)).label("exception_count"),
                func.min(invoices.c.due_date).label("first_due"),
                func.max(invoices.c.due_date).label("last_due"),
                func.max(invoices.c.created_at).label("last_ingested"),
                func.count(func.distinct(invoices.c.vendor_id)).label("vendor_count"),
            )
            .group_by(origin)
            .order_by(origin)
        )
        with self.engine.connect() as conn:
            rows = [dict(r) for r in conn.execute(stmt).mappings()]
            by_origin: dict[str, dict[str, int]] = {}
            for org, category, cnt in conn.execute(
                select(origin, exceptions.c.category, func.count())
                .select_from(exceptions.join(invoices, invoices.c.invoice_id == exceptions.c.invoice_id))
                .group_by(origin, exceptions.c.category)
            ):
                by_origin.setdefault(org, {})[category] = int(cnt)
            pay_files = {
                (f or "manual"): int(n)
                for f, n in conn.execute(select(payments.c.source_file, func.count()).group_by(payments.c.source_file))
            }
        for row in rows:
            row["exception_categories"] = by_origin.get(row["origin"], {})
        return [{"sources": rows, "payment_files": pay_files}] if rows else []

    def sync_events(self, limit: int = 40) -> list[dict[str, Any]]:
        stmt = (
            select(audit_logs.c.log_id, audit_logs.c.action, audit_logs.c.summary, audit_logs.c.created_at)
            .where(audit_logs.c.action.in_(("sync_real_data", "ingest_invoices", "ingest_payments")))
            .order_by(audit_logs.c.log_id.desc())
            .limit(limit)
        )
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings()]

    def recon_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        stmt = select(reconciliation_runs).order_by(reconciliation_runs.c.run_id.desc()).limit(limit)
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings()]

    # ------------------------------------------------------------------ corpus storage

    def stored_hashes(self) -> dict[str, tuple[str, str]]:
        """doc_key -> (content_hash, embedder) for everything already embedded."""
        with self.engine.connect() as conn:
            return {
                key: (digest, embedder)
                for key, digest, embedder in conn.execute(
                    select(rag_documents.c.doc_key, rag_documents.c.content_hash, rag_documents.c.embedder)
                )
            }

    def upsert_documents(self, rows: list[dict[str, Any]]) -> None:
        """Insert new rows and update changed ones in one transaction."""
        if not rows:
            return
        now = datetime.now(timezone.utc)
        keys = [r["doc_key"] for r in rows]
        with self.engine.begin() as conn:
            existing: set[str] = set()
            for start in range(0, len(keys), 500):
                chunk = keys[start:start + 500]
                existing.update(conn.execute(select(rag_documents.c.doc_key).where(rag_documents.c.doc_key.in_(chunk))).scalars())
            to_insert = [{**r, "updated_at": now} for r in rows if r["doc_key"] not in existing]
            if to_insert:
                conn.execute(insert(rag_documents), to_insert)
            for r in rows:
                if r["doc_key"] in existing:
                    conn.execute(
                        update(rag_documents)
                        .where(rag_documents.c.doc_key == r["doc_key"])
                        .values(
                            kind=r["kind"],
                            text=r["text"],
                            content_hash=r["content_hash"],
                            embedding=r["embedding"],
                            embedder=r["embedder"],
                            updated_at=now,
                        )
                    )

    def delete_documents(self, keys: list[str]) -> int:
        removed = 0
        with self.engine.begin() as conn:
            for start in range(0, len(keys), 500):
                chunk = keys[start:start + 500]
                removed += conn.execute(delete(rag_documents).where(rag_documents.c.doc_key.in_(chunk))).rowcount or 0
        return removed

    def load_documents(self, embedder: str) -> list[dict[str, Any]]:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(
                    rag_documents.c.doc_key,
                    rag_documents.c.kind,
                    rag_documents.c.text,
                    rag_documents.c.embedding,
                    rag_documents.c.updated_at,
                )
                .where(rag_documents.c.embedder == embedder)
                .order_by(rag_documents.c.doc_key)
            ).mappings()
            return [dict(r) for r in rows]

    RANK_METRICS = ("open_exceptions", "total_exceptions", "invoice_count", "invoice_amount", "unpaid_amount")

    def rank_vendors(self, metric: str, limit: int = 5, origin: str | None = None) -> list[dict[str, Any]]:
        """Exact, deterministic vendor ranking (the 'who has the most...' questions retrieval cannot answer)."""
        if metric not in self.RANK_METRICS:
            raise ValueError(f"unknown metric: {metric}")
        if metric in ("open_exceptions", "total_exceptions"):
            counted = (
                exceptions.c.status.in_(("open", "under_review")) if metric == "open_exceptions" else exceptions.c.exception_id.is_not(None)
            )
            value = func.count(exceptions.c.exception_id).filter(counted)
            stmt = (
                select(vendors.c.vendor_id, vendors.c.name, value.label("value"))
                .select_from(
                    vendors.join(invoices, invoices.c.vendor_id == vendors.c.vendor_id).join(
                        exceptions, exceptions.c.invoice_id == invoices.c.invoice_id
                    )
                )
            )
        else:
            if metric == "invoice_count":
                value = func.count(invoices.c.invoice_id)
            elif metric == "invoice_amount":
                value = func.coalesce(func.sum(invoices.c.amount), 0)
            else:  # unpaid_amount: invoices not yet matched to a payment
                value = func.coalesce(func.sum(case((invoices.c.status != "matched", invoices.c.amount), else_=0)), 0)
            stmt = select(vendors.c.vendor_id, vendors.c.name, value.label("value")).select_from(
                vendors.join(invoices, invoices.c.vendor_id == vendors.c.vendor_id)
            )
        if origin:
            stmt = stmt.where(invoices.c.origin == origin)
        stmt = stmt.group_by(vendors.c.vendor_id, vendors.c.name).having(value > 0)
        stmt = stmt.order_by(value.desc(), vendors.c.name).limit(max(1, min(int(limit), 20)))
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [
            {"vendor_id": r.vendor_id, "id": f"vendor:{r.vendor_id}", "name": r.name, "value": round(float(r.value), 2)}
            for r in rows
        ]

    def stats(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            per_kind = {
                kind: int(n)
                for kind, n in conn.execute(select(rag_documents.c.kind, func.count()).group_by(rag_documents.c.kind))
            }
            embedders = {
                name: int(n)
                for name, n in conn.execute(select(rag_documents.c.embedder, func.count()).group_by(rag_documents.c.embedder))
            }
            last = conn.execute(select(func.max(rag_documents.c.updated_at))).scalar_one()
        return {"documents": sum(per_kind.values()), "by_kind": per_kind, "by_embedder": embedders, "last_indexed_at": _s(last)}
