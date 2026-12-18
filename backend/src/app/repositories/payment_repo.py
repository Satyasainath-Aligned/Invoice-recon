"""SQL repository for bank payments and quarantine records."""
import json
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import and_, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from app.db.schema import payments, quarantine_records


def _dialect_insert(conn: Connection):
    return pg_insert if conn.dialect.name == "postgresql" else sqlite_insert


class PaymentRepository:
    """Data access layer for bank payments and quarantine records."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def list_page(
        self,
        *,
        search: str | None = None,
        paid_from: date | None = None,
        paid_to: date | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        filters = []
        if search:
            term = f"%{search.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(payments.c.payment_id).like(term),
                    func.lower(payments.c.invoice_ref).like(term),
                    func.lower(payments.c.payer_name).like(term),
                )
            )
        if paid_from is not None:
            filters.append(payments.c.paid_on >= paid_from)
        if paid_to is not None:
            filters.append(payments.c.paid_on <= paid_to)

        where_clause = and_(*filters) if filters else None
        count_query = select(func.count()).select_from(payments)
        data_query = select(payments).order_by(payments.c.payment_id).limit(limit).offset(offset)
        if where_clause is not None:
            count_query = count_query.where(where_clause)
            data_query = data_query.where(where_clause)

        with self.engine.connect() as conn:
            total = int(conn.execute(count_query).scalar_one())
            items = [dict(row) for row in conn.execute(data_query).mappings()]
        return items, total

    def get(self, payment_id: str) -> dict[str, Any] | None:
        query = select(payments).where(payments.c.payment_id == payment_id)
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.get(payload["payment_id"]) is not None:
            raise KeyError(payload["payment_id"])
        now = datetime.now(timezone.utc)
        with self.engine.begin() as conn:
            conn.execute(
                insert(payments).values(
                    payment_id=payload["payment_id"],
                    invoice_ref=payload["invoice_ref"],
                    payer_name=payload["payer_name"],
                    amount_paid=payload["amount_paid"],
                    paid_on=payload["paid_on"],
                    source_file=payload.get("source_file"),
                    created_at=now,
                )
            )
        created = self.get(payload["payment_id"])
        assert created is not None
        return created

    def upsert_many(self, rows: list[dict[str, Any]], source_file: str | None = None) -> int:
        if not rows:
            return 0
        now = datetime.now(timezone.utc)
        db_rows = [
            {
                "payment_id": r["payment_id"],
                "invoice_ref": r["invoice_ref"],
                "payer_name": r["payer_name"],
                "amount_paid": r["amount_paid"],
                "paid_on": r["paid_on"],
                "source_file": r.get("source_file") or source_file,
                "created_at": now,
            }
            for r in rows
        ]
        with self.engine.begin() as conn:
            stmt = _dialect_insert(conn)(payments)
            stmt = stmt.on_conflict_do_update(
                index_elements=["payment_id"],
                set_={
                    "invoice_ref": stmt.excluded.invoice_ref,
                    "payer_name": stmt.excluded.payer_name,
                    "amount_paid": stmt.excluded.amount_paid,
                    "paid_on": stmt.excluded.paid_on,
                    "source_file": stmt.excluded.source_file,
                },
            )
            conn.execute(stmt, db_rows)
        return len(rows)

    def count(self) -> int:
        with self.engine.connect() as conn:
            return int(conn.execute(select(func.count()).select_from(payments)).scalar_one())

    def add_quarantine_many(
        self,
        *,
        source_type: str,
        batch_id: str,
        bad_rows: list[dict[str, Any]],
    ) -> int:
        if not bad_rows:
            return 0
        now = datetime.now(timezone.utc)
        records = [
            {
                "source_type": source_type,
                "batch_id": batch_id,
                "raw_payload": json.dumps(row["raw_payload"], default=str),
                "errors": row["errors"],
                "status": "pending",
                "created_at": now,
            }
            for row in bad_rows
        ]
        with self.engine.begin() as conn:
            conn.execute(insert(quarantine_records), records)
        return len(records)

    def list_quarantine(
        self,
        *,
        status: str | None = None,
        source_type: str | None = None,
    ) -> list[dict[str, Any]]:
        query = select(quarantine_records).order_by(quarantine_records.c.quarantine_id.desc())
        if status is not None:
            query = query.where(quarantine_records.c.status == status)
        if source_type is not None:
            query = query.where(quarantine_records.c.source_type == source_type)
        with self.engine.connect() as conn:
            rows = conn.execute(query).mappings().all()
        return [
            {**dict(r), "raw_payload": json.loads(r["raw_payload"])}
            for r in rows
        ]

    def get_quarantine(self, quarantine_id: int) -> dict[str, Any] | None:
        query = select(quarantine_records).where(quarantine_records.c.quarantine_id == quarantine_id)
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        if row is None:
            return None
        return {**dict(row), "raw_payload": json.loads(row["raw_payload"])}

    def update_quarantine_status(
        self,
        quarantine_id: int,
        status: str,
        raw_payload: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        values: dict[str, Any] = {"status": status}
        if raw_payload is not None:
            values["raw_payload"] = json.dumps(raw_payload, default=str)
        with self.engine.begin() as conn:
            result = conn.execute(
                update(quarantine_records)
                .where(quarantine_records.c.quarantine_id == quarantine_id)
                .values(**values)
            )
        if result.rowcount == 0:
            return None
        return self.get_quarantine(quarantine_id)

    def quarantine_counts(self) -> dict[str, int]:
        query = select(
            quarantine_records.c.status,
            func.count().label("cnt"),
        ).group_by(quarantine_records.c.status)
        counts = {"pending": 0, "reprocessed": 0, "discarded": 0}
        with self.engine.connect() as conn:
            for row in conn.execute(query).mappings():
                counts[row["status"]] = int(row["cnt"])
        return counts
