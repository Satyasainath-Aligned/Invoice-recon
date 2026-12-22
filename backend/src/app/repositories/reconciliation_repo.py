"""SQL repository for reconciliation runs, matches, exceptions, and dashboard metrics."""
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import and_, case, delete, func, insert, or_, select, text, update
from sqlalchemy.engine import Connection, Engine

from app.db.schema import (
    exceptions,
    invoices,
    payments,
    quarantine_records,
    reconciliation_matches,
    reconciliation_runs,
    vendors,
)

SQL_DIR = Path(__file__).resolve().parents[1] / "sql" / "recon"


class ReconciliationRepository:
    """Data access layer for reconciliation queries, matches, exceptions, and KPIs."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def run_sql_file(self, filename: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Execute a named SQL query file under sql/recon/ and return dict rows."""
        sql_text = (SQL_DIR / filename).read_text(encoding="utf-8")
        with self.engine.connect() as conn:
            result = conn.execute(text(sql_text), params or {})
            return [dict(row) for row in result.mappings()]

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        query = select(reconciliation_runs).order_by(reconciliation_runs.c.run_id.desc()).limit(limit)
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(query).mappings()]

    def get_latest_run(self) -> dict[str, Any] | None:
        runs = self.list_runs(limit=1)
        return runs[0] if runs else None

    def list_matches(self, match_type: str | None = None) -> list[dict[str, Any]]:
        query = (
            select(
                reconciliation_matches.c.match_id,
                reconciliation_matches.c.run_id,
                reconciliation_matches.c.invoice_id,
                reconciliation_matches.c.payment_id,
                vendors.c.name.label("vendor"),
                payments.c.payer_name,
                invoices.c.amount.label("invoice_amount"),
                payments.c.amount_paid,
                reconciliation_matches.c.match_type,
                reconciliation_matches.c.matched_amount,
                reconciliation_matches.c.confidence,
                reconciliation_matches.c.created_by,
                reconciliation_matches.c.created_at,
            )
            .join(invoices, invoices.c.invoice_id == reconciliation_matches.c.invoice_id)
            .join(vendors, vendors.c.vendor_id == invoices.c.vendor_id)
            .join(payments, payments.c.payment_id == reconciliation_matches.c.payment_id)
            .order_by(reconciliation_matches.c.invoice_id, reconciliation_matches.c.payment_id)
        )
        if match_type is not None:
            query = query.where(reconciliation_matches.c.match_type == match_type)
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(query).mappings()]

    def get_manual_matches(self) -> list[dict[str, Any]]:
        query = select(reconciliation_matches).where(reconciliation_matches.c.match_type == "manual")
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(query).mappings()]

    def persist_reconciliation_run(
        self,
        *,
        triggered_by: int | None,
        auto_matches: list[dict[str, Any]],
        candidate_exceptions: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Atomically persist run results, matches, idempotent exceptions, and invoice statuses."""
        now = datetime.now(timezone.utc)
        with self.engine.begin() as conn:
            total_invoices = int(conn.execute(select(func.count()).select_from(invoices)).scalar_one())
            total_payments = int(conn.execute(select(func.count()).select_from(payments)).scalar_one())

            run_row = conn.execute(
                insert(reconciliation_runs)
                .values(
                    triggered_by=triggered_by,
                    started_at=now,
                    status="running",
                    total_invoices=total_invoices,
                    total_payments=total_payments,
                )
                .returning(reconciliation_runs)
            ).mappings().one()
            run_id = int(run_row["run_id"])

            # Preserve clerk manual matches; refresh automated matches for this run
            conn.execute(delete(reconciliation_matches).where(reconciliation_matches.c.match_type != "manual"))
            if auto_matches:
                conn.execute(
                    insert(reconciliation_matches),
                    [
                        {
                            "run_id": run_id,
                            "invoice_id": m["invoice_id"],
                            "payment_id": m["payment_id"],
                            "match_type": m["match_type"],
                            "matched_amount": m["matched_amount"],
                            "confidence": m["confidence"],
                            "created_by": triggered_by,
                            "created_at": now,
                        }
                        for m in auto_matches
                    ],
                )

            self._sync_exceptions_in_tx(conn, run_id, now, candidate_exceptions)
            matched_inv_count, active_exc_count = self._sync_invoice_statuses_in_tx(conn, now)

            finished = datetime.now(timezone.utc)
            updated_run = conn.execute(
                update(reconciliation_runs)
                .where(reconciliation_runs.c.run_id == run_id)
                .values(
                    finished_at=finished,
                    status="completed",
                    matched_count=matched_inv_count,
                    exception_count=active_exc_count,
                )
                .returning(reconciliation_runs)
            ).mappings().one()
            return dict(updated_run)

    def _exc_key(self, category: str, invoice_id: str | None, payment_id: str | None) -> tuple[str, str, str]:
        return (category, invoice_id or "", payment_id or "")

    def _sync_exceptions_in_tx(
        self,
        conn: Connection,
        run_id: int,
        now: datetime,
        candidates: list[dict[str, Any]],
    ) -> None:
        existing_rows = [dict(r) for r in conn.execute(select(exceptions)).mappings()]
        by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
        for row in existing_rows:
            key = self._exc_key(row["category"], row["invoice_id"], row["payment_id"])
            # Prefer active record if multiple historical records ever existed
            prev = by_key.get(key)
            if prev is None or row["status"] in ("open", "under_review"):
                by_key[key] = row

        candidate_by_key = {
            self._exc_key(c["category"], c.get("invoice_id"), c.get("payment_id")): c
            for c in candidates
        }

        # Auto-resolve active exceptions whose underlying discrepancy disappeared
        for key, existing in by_key.items():
            if existing["status"] in ("open", "under_review") and key not in candidate_by_key:
                conn.execute(
                    update(exceptions)
                    .where(exceptions.c.exception_id == existing["exception_id"])
                    .values(
                        status="resolved",
                        resolution_note=f"Auto-resolved by reconciliation run #{run_id}",
                        resolved_at=now,
                    )
                )

        # Insert new exceptions or refresh active ones; leave resolved/dismissed ones untouched
        to_insert: list[dict[str, Any]] = []
        for key, cand in candidate_by_key.items():
            existing = by_key.get(key)
            if existing is None:
                to_insert.append(
                    {
                        "run_id": run_id,
                        "category": cand["category"],
                        "severity": cand["severity"],
                        "status": "open",
                        "invoice_id": cand.get("invoice_id"),
                        "payment_id": cand.get("payment_id"),
                        "detail": cand["detail"],
                        "created_at": now,
                    }
                )
            elif existing["status"] in ("open", "under_review"):
                conn.execute(
                    update(exceptions)
                    .where(exceptions.c.exception_id == existing["exception_id"])
                    .values(run_id=run_id, severity=cand["severity"], detail=cand["detail"])
                )

        if to_insert:
            conn.execute(insert(exceptions), to_insert)

    def _sync_invoice_statuses_in_tx(self, conn: Connection, now: datetime) -> tuple[int, int]:
        active_exc_rows = conn.execute(
            select(exceptions.c.exception_id, exceptions.c.invoice_id)
            .where(exceptions.c.status.in_(["open", "under_review"]))
        ).all()
        exc_invoice_ids = {r[1] for r in active_exc_rows if r[1] is not None}

        matched_invoice_ids = {
            r[0]
            for r in conn.execute(select(reconciliation_matches.c.invoice_id)).all()
        }

        all_invoice_ids = [r[0] for r in conn.execute(select(invoices.c.invoice_id)).all()]
        matched_count = 0
        for inv_id in all_invoice_ids:
            if inv_id in exc_invoice_ids:
                new_status = "exception"
            elif inv_id in matched_invoice_ids:
                new_status = "matched"
                matched_count += 1
            else:
                new_status = "open"
            conn.execute(
                update(invoices)
                .where(invoices.c.invoice_id == inv_id)
                .values(status=new_status, updated_at=now)
            )
        return matched_count, len(active_exc_rows)

    def create_manual_match(
        self,
        *,
        invoice_id: str,
        payment_id: str,
        note: str | None,
        actor_user_id: int | None,
    ) -> dict[str, Any]:
        """Link an invoice and payment manually, resolving open missing/orphan exceptions."""
        now = datetime.now(timezone.utc)
        with self.engine.begin() as conn:
            inv = conn.execute(select(invoices).where(invoices.c.invoice_id == invoice_id)).mappings().first()
            pay = conn.execute(select(payments).where(payments.c.payment_id == payment_id)).mappings().first()
            if inv is None:
                raise LookupError(f"Invoice {invoice_id} not found")
            if pay is None:
                raise LookupError(f"Payment {payment_id} not found")

            existing = conn.execute(
                select(reconciliation_matches).where(
                    and_(
                        reconciliation_matches.c.invoice_id == invoice_id,
                        reconciliation_matches.c.payment_id == payment_id,
                    )
                )
            ).mappings().first()

            matched_amt = min(float(inv["amount"]), float(pay["amount_paid"]))
            if existing is None:
                inserted = conn.execute(
                    insert(reconciliation_matches)
                    .values(
                        run_id=None,
                        invoice_id=invoice_id,
                        payment_id=payment_id,
                        match_type="manual",
                        matched_amount=matched_amt,
                        confidence=1.0,
                        created_by=actor_user_id,
                        created_at=now,
                    )
                    .returning(reconciliation_matches.c.match_id)
                ).scalar_one()
                match_id = int(inserted)
            else:
                match_id = int(existing["match_id"])
                conn.execute(
                    update(reconciliation_matches)
                    .where(reconciliation_matches.c.match_id == match_id)
                    .values(match_type="manual", matched_amount=matched_amt, created_by=actor_user_id)
                )

            res_note = note or f"Manually matched {invoice_id} with {payment_id}"
            conn.execute(
                update(exceptions)
                .where(
                    and_(
                        exceptions.c.status.in_(["open", "under_review"]),
                        or_(
                            and_(exceptions.c.category == "missing_payment", exceptions.c.invoice_id == invoice_id),
                            and_(exceptions.c.category == "unknown_reference", exceptions.c.payment_id == payment_id),
                            and_(exceptions.c.category == "reference_format", exceptions.c.payment_id == payment_id),
                        ),
                    )
                )
                .values(
                    status="resolved",
                    resolution_note=res_note,
                    resolved_by=actor_user_id,
                    resolved_at=now,
                )
            )
            self._sync_invoice_statuses_in_tx(conn, now)

        return next(m for m in self.list_matches() if m["match_id"] == match_id)

    def list_exceptions(
        self,
        *,
        status: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        query = select(exceptions).order_by(exceptions.c.exception_id.desc())
        if status is not None:
            query = query.where(exceptions.c.status == status)
        if category is not None:
            query = query.where(exceptions.c.category == category)
        if severity is not None:
            query = query.where(exceptions.c.severity == severity)
        if search:
            term = f"%{search.strip().lower()}%"
            query = query.where(
                or_(
                    func.lower(func.coalesce(exceptions.c.invoice_id, "")).like(term),
                    func.lower(func.coalesce(exceptions.c.payment_id, "")).like(term),
                    func.lower(exceptions.c.detail).like(term),
                )
            )
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(query).mappings()]

    def get_exception(self, exception_id: int) -> dict[str, Any] | None:
        query = select(exceptions).where(exceptions.c.exception_id == exception_id)
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None

    def update_exception(
        self,
        *,
        exception_id: int,
        status: str,
        resolution_note: str | None,
        mark_invoice_matched: bool,
        actor_user_id: int | None,
    ) -> dict[str, Any] | None:
        now = datetime.now(timezone.utc)
        with self.engine.begin() as conn:
            existing = conn.execute(
                select(exceptions).where(exceptions.c.exception_id == exception_id)
            ).mappings().first()
            if existing is None:
                return None

            values: dict[str, Any] = {"status": status}
            if resolution_note is not None:
                values["resolution_note"] = resolution_note
            if status in ("resolved", "dismissed"):
                values["resolved_by"] = actor_user_id
                values["resolved_at"] = now

            conn.execute(
                update(exceptions).where(exceptions.c.exception_id == exception_id).values(**values)
            )

            if mark_invoice_matched and existing["invoice_id"] is not None:
                conn.execute(
                    update(invoices)
                    .where(invoices.c.invoice_id == existing["invoice_id"])
                    .values(status="matched", updated_at=now)
                )
            elif existing["invoice_id"] is not None:
                self._sync_invoice_statuses_in_tx(conn, now)

        return self.get_exception(exception_id)

    def dashboard_summary(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            inv_row = conn.execute(
                select(
                    func.count(invoices.c.invoice_id).label("total_invoices"),
                    func.coalesce(func.sum(invoices.c.amount), 0.0).label("total_invoiced_amount"),
                    func.coalesce(func.sum(case((invoices.c.status == "matched", 1), else_=0)), 0).label("matched_invoices"),
                    func.coalesce(func.sum(case((invoices.c.status == "open", 1), else_=0)), 0).label("open_invoices"),
                    func.coalesce(func.sum(case((invoices.c.status == "exception", 1), else_=0)), 0).label("exception_invoices"),
                    func.coalesce(
                        func.sum(case((invoices.c.status.in_(["open", "exception"]), invoices.c.amount), else_=0.0)),
                        0.0,
                    ).label("open_exposure_amount"),
                )
            ).mappings().one()

            pay_row = conn.execute(
                select(
                    func.count(payments.c.payment_id).label("total_payments"),
                    func.coalesce(func.sum(payments.c.amount_paid), 0.0).label("total_payments_amount"),
                )
            ).mappings().one()

            active_exc_rows = conn.execute(
                select(
                    exceptions.c.severity,
                    func.count().label("cnt"),
                )
                .where(exceptions.c.status.in_(["open", "under_review"]))
                .group_by(exceptions.c.severity)
            ).mappings().all()
            sev_counts = {"high": 0, "medium": 0, "low": 0}
            for r in active_exc_rows:
                sev_counts[r["severity"]] = int(r["cnt"])
            active_exc = sum(sev_counts.values())
            quarantine_pending = int(
                conn.execute(
                    select(func.count())
                    .select_from(quarantine_records)
                    .where(quarantine_records.c.status == "pending")
                ).scalar_one()
            )

        total_inv = int(inv_row["total_invoices"])
        matched_inv = int(inv_row["matched_invoices"])
        match_rate = round((matched_inv / total_inv) * 100.0, 2) if total_inv > 0 else 0.0

        return {
            "total_invoices": total_inv,
            "total_payments": int(pay_row["total_payments"]),
            "total_invoiced_amount": round(float(inv_row["total_invoiced_amount"]), 2),
            "total_payments_amount": round(float(pay_row["total_payments_amount"]), 2),
            "matched_invoices": matched_inv,
            "open_invoices": int(inv_row["open_invoices"]),
            "exception_invoices": int(inv_row["exception_invoices"]),
            "match_rate_percent": match_rate,
            "open_exposure_amount": round(float(inv_row["open_exposure_amount"]), 2),
            "active_exceptions_count": active_exc,
            "high_severity_exceptions": sev_counts["high"],
            "medium_severity_exceptions": sev_counts["medium"],
            "low_severity_exceptions": sev_counts["low"],
            "quarantine_pending_count": quarantine_pending,
            "last_run": self.get_latest_run(),
        }

    def dashboard_charts(self) -> dict[str, Any]:
        with self.engine.connect() as conn:
            status_rows = conn.execute(
                select(
                    invoices.c.status,
                    func.count(invoices.c.invoice_id).label("count"),
                    func.coalesce(func.sum(invoices.c.amount), 0.0).label("amount"),
                )
                .group_by(invoices.c.status)
                .order_by(invoices.c.status)
            ).mappings().all()

            exc_rows = conn.execute(
                select(
                    exceptions.c.category,
                    func.coalesce(
                        func.sum(case((exceptions.c.status.in_(["open", "under_review"]), 1), else_=0)),
                        0,
                    ).label("open_count"),
                    func.count(exceptions.c.exception_id).label("total_count"),
                )
                .group_by(exceptions.c.category)
                .order_by(exceptions.c.category)
            ).mappings().all()

            top_vendor_rows = conn.execute(
                select(
                    vendors.c.name.label("vendor"),
                    func.count(invoices.c.invoice_id).label("invoice_count"),
                    func.coalesce(func.sum(invoices.c.amount), 0.0).label("total_amount"),
                    func.coalesce(func.sum(case((invoices.c.status == "matched", 1), else_=0)), 0).label("matched_count"),
                )
                .join(invoices, invoices.c.vendor_id == vendors.c.vendor_id)
                .group_by(vendors.c.vendor_id, vendors.c.name)
                .order_by(func.sum(invoices.c.amount).desc())
                .limit(6)
            ).mappings().all()

        return {
            "invoice_status_breakdown": [
                {"status": r["status"], "count": int(r["count"]), "amount": round(float(r["amount"]), 2)}
                for r in status_rows
            ],
            "exception_category_breakdown": [
                {
                    "category": r["category"],
                    "open_count": int(r["open_count"]),
                    "total_count": int(r["total_count"]),
                }
                for r in exc_rows
            ],
            "top_vendors": [
                {
                    "vendor": r["vendor"],
                    "invoice_count": int(r["invoice_count"]),
                    "total_amount": round(float(r["total_amount"]), 2),
                    "matched_count": int(r["matched_count"]),
                    "match_rate_percent": round((int(r["matched_count"]) / int(r["invoice_count"])) * 100.0, 1)
                    if int(r["invoice_count"]) > 0
                    else 0.0,
                }
                for r in top_vendor_rows
            ],
        }

    def dashboard_aging(self, as_of: date | None = None) -> dict[str, Any]:
        """Bucket live unpaid invoices (`open` and `exception`) into CR-24 aging intervals."""
        labels = ("not yet", "0-30", "31-60", "61-90", "91-120", "120+")
        ref_date = as_of or date.today()
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(invoices.c.invoice_id, invoices.c.amount, invoices.c.due_date)
                .where(invoices.c.status.in_(["open", "exception"]))
                .order_by(invoices.c.invoice_id)
            ).mappings().all()

        counts = [0] * len(labels)
        amounts = [0.0] * len(labels)
        ids: list[list[str]] = [[] for _ in labels]
        for row in rows:
            days = (ref_date - row["due_date"]).days
            if days < 0:
                idx = 0
            elif days <= 30:
                idx = 1
            elif days <= 60:
                idx = 2
            elif days <= 90:
                idx = 3
            elif days <= 120:
                idx = 4
            else:
                idx = 5
            counts[idx] += 1
            amounts[idx] += float(row["amount"])
            ids[idx].append(row["invoice_id"])

        return {
            "as_of": ref_date.isoformat(),
            "total_unpaid_count": sum(counts),
            "total_unpaid_amount": round(sum(amounts), 2),
            "over_90_count": sum(counts[4:]),
            "buckets": [
                {
                    "label": label,
                    "count": counts[i],
                    "amount": round(amounts[i], 2),
                    "invoice_ids": ids[i],
                }
                for i, label in enumerate(labels)
            ],
        }
