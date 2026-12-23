"""SQL repository for invoices."""
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import and_, case, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from app.db.schema import invoices, vendors
from app.repositories.vendor_repo import VendorRepository


def _dialect_insert(conn: Connection):
    return pg_insert if conn.dialect.name == "postgresql" else sqlite_insert


class InvoiceRepository:
    """Data access layer for invoices joined with vendor names."""

    def __init__(self, engine: Engine):
        self.engine = engine
        self.vendor_repo = VendorRepository(engine)

    def _base_select(self):
        return select(
            invoices.c.invoice_id,
            invoices.c.vendor_id,
            vendors.c.name.label("vendor"),
            invoices.c.amount,
            invoices.c.due_date,
            invoices.c.status,
            invoices.c.notes,
            invoices.c.received_on,
            invoices.c.po_number,
            invoices.c.has_po,
            invoices.c.line_count,
            invoices.c.origin,
            invoices.c.created_at,
            invoices.c.updated_at,
        ).join(vendors, vendors.c.vendor_id == invoices.c.vendor_id)

    def list_page(
        self,
        *,
        status: str | None = None,
        vendor: str | None = None,
        search: str | None = None,
        due_from: date | None = None,
        due_to: date | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        filters = []
        if status is not None:
            filters.append(invoices.c.status == status)
        if vendor is not None:
            filters.append(func.lower(vendors.c.name) == vendor.strip().lower())
        if search:
            term = f"%{search.strip().lower()}%"
            filters.append(
                or_(
                    func.lower(invoices.c.invoice_id).like(term),
                    func.lower(vendors.c.name).like(term),
                )
            )
        if due_from is not None:
            filters.append(invoices.c.due_date >= due_from)
        if due_to is not None:
            filters.append(invoices.c.due_date <= due_to)

        where_clause = and_(*filters) if filters else None

        count_query = select(func.count()).select_from(
            invoices.join(vendors, vendors.c.vendor_id == invoices.c.vendor_id)
        )
        data_query = self._base_select().order_by(invoices.c.invoice_id).limit(limit).offset(offset)
        if where_clause is not None:
            count_query = count_query.where(where_clause)
            data_query = data_query.where(where_clause)

        with self.engine.connect() as conn:
            total = int(conn.execute(count_query).scalar_one())
            items = [dict(row) for row in conn.execute(data_query).mappings()]
        return items, total

    def get(self, invoice_id: str) -> dict[str, Any] | None:
        query = self._base_select().where(invoices.c.invoice_id == invoice_id)
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None

    def create(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.get(payload["invoice_id"]) is not None:
            raise KeyError(payload["invoice_id"])
        now = datetime.now(timezone.utc)
        with self.engine.begin() as conn:
            vendor_map = self.vendor_repo.upsert_many_in_tx(conn, [payload["vendor"]])
            vendor_id = vendor_map[payload["vendor"].strip()]
            conn.execute(
                insert(invoices).values(
                    invoice_id=payload["invoice_id"],
                    vendor_id=vendor_id,
                    amount=payload["amount"],
                    due_date=payload["due_date"],
                    status=payload.get("status", "open"),
                    notes=payload.get("notes"),
                    received_on=payload.get("received_on"),
                    po_number=payload.get("po_number"),
                    has_po=payload.get("has_po"),
                    line_count=payload.get("line_count"),
                    origin=payload.get("origin"),
                    created_at=now,
                    updated_at=now,
                )
            )
        created = self.get(payload["invoice_id"])
        assert created is not None
        return created

    def update(self, invoice_id: str, changes: dict[str, Any]) -> dict[str, Any] | None:
        updates = {**changes, "updated_at": datetime.now(timezone.utc)}
        with self.engine.begin() as conn:
            result = conn.execute(
                update(invoices).where(invoices.c.invoice_id == invoice_id).values(**updates)
            )
        if result.rowcount == 0:
            return None
        return self.get(invoice_id)

    def upsert_many(self, rows: list[dict[str, Any]]) -> int:
        """Idempotently insert or update a batch of validated invoice dicts."""
        if not rows:
            return 0
        now = datetime.now(timezone.utc)
        with self.engine.begin() as conn:
            vendor_map = self.vendor_repo.upsert_many_in_tx(conn, [r["vendor"] for r in rows])
            db_rows = [
                {
                    "invoice_id": r["invoice_id"],
                    "vendor_id": vendor_map[r["vendor"].strip()],
                    "amount": r["amount"],
                    "due_date": r["due_date"],
                    "status": r.get("status", "open"),
                    "notes": r.get("notes"),
                    "received_on": r.get("received_on"),
                    "po_number": r.get("po_number"),
                    "has_po": r.get("has_po"),
                    "line_count": r.get("line_count"),
                    "origin": r.get("origin"),
                    "created_at": now,
                    "updated_at": now,
                }
                for r in rows
            ]
            stmt = _dialect_insert(conn)(invoices)
            stmt = stmt.on_conflict_do_update(
                index_elements=["invoice_id"],
                set_={
                    "vendor_id": stmt.excluded.vendor_id,
                    "amount": stmt.excluded.amount,
                    "due_date": stmt.excluded.due_date,
                    "status": case(
                        (
                            or_(invoices.c.status == "matched", invoices.c.status == "exception"),
                            invoices.c.status,
                        ),
                        else_=stmt.excluded.status,
                    ),
                    "updated_at": stmt.excluded.updated_at,
                    "received_on": stmt.excluded.received_on,
                    "po_number": stmt.excluded.po_number,
                    "has_po": stmt.excluded.has_po,
                    "line_count": stmt.excluded.line_count,
                    "origin": stmt.excluded.origin,
                },
            )
            conn.execute(stmt, db_rows)
        return len(rows)

    def latest_due_date_for_notes_prefix(self, prefix: str) -> str | None:
        """Newest `due_date` (ISO string) among invoices whose notes start with `prefix`."""
        escaped = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        with self.engine.connect() as conn:
            value = conn.execute(
                select(func.max(invoices.c.due_date)).where(invoices.c.notes.like(f"{escaped}%", escape="\\"))
            ).scalar_one_or_none()
        if value is None:
            return None
        return value.isoformat() if isinstance(value, date) else str(value)[:10]

    def count(self) -> int:
        with self.engine.connect() as conn:
            return int(conn.execute(select(func.count()).select_from(invoices)).scalar_one())
