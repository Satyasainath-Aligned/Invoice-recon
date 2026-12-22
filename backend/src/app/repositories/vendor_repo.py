"""SQL repository for vendors and vendor-level invoice aggregations."""
from typing import Any

from sqlalchemy import case, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from app.db.schema import invoices, vendors


def _dialect_insert(conn: Connection):
    return pg_insert if conn.dialect.name == "postgresql" else sqlite_insert


class VendorRepository:
    """Data access layer for vendors."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def get_or_create_in_tx(self, conn: Connection, name: str) -> int:
        """Return vendor_id for name, creating the vendor inside the caller's transaction if needed."""
        clean_name = name.strip()
        conn.execute(
            _dialect_insert(conn)(vendors)
            .values(name=clean_name)
            .on_conflict_do_nothing(index_elements=["name"])
        )
        return int(conn.execute(select(vendors.c.vendor_id).where(vendors.c.name == clean_name)).scalar_one())

    def upsert_many_in_tx(self, conn: Connection, names: list[str]) -> dict[str, int]:
        """Ensure every vendor name exists and return {name: vendor_id}."""
        clean_names = sorted({n.strip() for n in names if n and n.strip()})
        if clean_names:
            stmt = _dialect_insert(conn)(vendors).on_conflict_do_nothing(index_elements=["name"])
            conn.execute(stmt, [{"name": n} for n in clean_names])
        rows = conn.execute(
            select(vendors.c.name, vendors.c.vendor_id).where(vendors.c.name.in_(clean_names))
        ).all() if clean_names else []
        return {name: int(vid) for name, vid in rows}

    def list_summaries(self) -> list[dict[str, Any]]:
        """Return every vendor with invoice count, total amount, and status breakdown."""
        query = (
            select(
                vendors.c.vendor_id,
                vendors.c.name,
                vendors.c.do_not_contact,
                func.count(invoices.c.invoice_id).label("invoice_count"),
                func.coalesce(func.sum(invoices.c.amount), 0.0).label("total_amount"),
                func.coalesce(func.sum(case((invoices.c.status == "open", 1), else_=0)), 0).label("open_count"),
                func.coalesce(func.sum(case((invoices.c.status == "matched", 1), else_=0)), 0).label("matched_count"),
                func.coalesce(func.sum(case((invoices.c.status == "exception", 1), else_=0)), 0).label("exception_count"),
            )
            .outerjoin(invoices, invoices.c.vendor_id == vendors.c.vendor_id)
            .group_by(vendors.c.vendor_id, vendors.c.name, vendors.c.do_not_contact)
            .order_by(vendors.c.name)
        )
        with self.engine.connect() as conn:
            return [
                {
                    **dict(row),
                    "do_not_contact": bool(row["do_not_contact"]),
                    "total_amount": round(float(row["total_amount"]), 2),
                }
                for row in conn.execute(query).mappings()
            ]

    def get_summary(self, vendor_id: int) -> dict[str, Any] | None:
        query = (
            select(
                vendors.c.vendor_id,
                vendors.c.name,
                vendors.c.do_not_contact,
                func.count(invoices.c.invoice_id).label("invoice_count"),
                func.coalesce(func.sum(invoices.c.amount), 0.0).label("total_amount"),
                func.coalesce(func.sum(case((invoices.c.status == "open", 1), else_=0)), 0).label("open_count"),
                func.coalesce(func.sum(case((invoices.c.status == "matched", 1), else_=0)), 0).label("matched_count"),
                func.coalesce(func.sum(case((invoices.c.status == "exception", 1), else_=0)), 0).label("exception_count"),
            )
            .outerjoin(invoices, invoices.c.vendor_id == vendors.c.vendor_id)
            .where(vendors.c.vendor_id == vendor_id)
            .group_by(vendors.c.vendor_id, vendors.c.name, vendors.c.do_not_contact)
        )
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        if row is None:
            return None
        return {
            **dict(row),
            "do_not_contact": bool(row["do_not_contact"]),
            "total_amount": round(float(row["total_amount"]), 2),
        }

    def update_do_not_contact(self, vendor_id: int, do_not_contact: bool) -> dict[str, Any] | None:
        """Persist a vendor's contact-suppression flag and return the updated summary."""
        with self.engine.begin() as conn:
            result = conn.execute(
                update(vendors).where(vendors.c.vendor_id == vendor_id).values(do_not_contact=do_not_contact)
            )
        if result.rowcount == 0:
            return None
        return self.get_summary(vendor_id)

    def count(self) -> int:
        with self.engine.connect() as conn:
            return int(conn.execute(select(func.count()).select_from(vendors)).scalar_one())
