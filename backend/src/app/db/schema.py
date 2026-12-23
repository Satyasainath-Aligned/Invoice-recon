"""Canonical relational database schema for the Invoice & Payment Reconciliation app."""
import sys

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.schema import CreateIndex, CreateTable

NAMING = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "ix": "ix_%(column_0_label)s",
}
metadata = MetaData(naming_convention=NAMING)

users = Table(
    "users",
    metadata,
    Column("user_id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(50), nullable=False, unique=True),
    Column("email", String(255), nullable=False, unique=True),
    Column("full_name", String(120), nullable=False),
    Column("password_hash", String(255), nullable=False),
    Column("role", String(20), nullable=False, server_default="viewer"),
    Column("is_active", Boolean, nullable=False, server_default="1"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("role IN ('viewer', 'clerk', 'admin')", name="user_role_allowed"),
)

vendors = Table(
    "vendors",
    metadata,
    Column("vendor_id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(100), nullable=False, unique=True),
    Column("do_not_contact", Boolean, nullable=True, server_default="0"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

invoices = Table(
    "invoices",
    metadata,
    Column("invoice_id", String(20), primary_key=True),
    Column("vendor_id", Integer, ForeignKey("vendors.vendor_id"), nullable=False),
    Column("amount", Numeric(12, 2, asdecimal=False), nullable=False),
    Column("due_date", Date, nullable=False),
    Column("status", String(20), nullable=False, server_default="open"),
    Column("notes", Text, nullable=True),
    Column("received_on", Date, nullable=True),
    Column("po_number", String(50), nullable=True),
    Column("has_po", Boolean, nullable=True),
    Column("line_count", Integer, nullable=True),
    Column("origin", String(50), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("amount >= 0", name="invoice_amount_non_negative"),
    CheckConstraint("status IN ('open', 'matched', 'exception')", name="invoice_status_allowed"),
)
Index("ix_invoices_status_due_date", invoices.c.status, invoices.c.due_date)

# Intentionally has no FK on invoice_ref so orphan or messy bank references are stored and flagged.
payments = Table(
    "payments",
    metadata,
    Column("payment_id", String(20), primary_key=True),
    Column("invoice_ref", String(50), nullable=False),
    Column("payer_name", String(100), nullable=False),
    Column("amount_paid", Numeric(12, 2, asdecimal=False), nullable=False),
    Column("paid_on", Date, nullable=False),
    Column("source_file", String(255), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("amount_paid >= 0", name="payment_amount_non_negative"),
)
Index("ix_payments_invoice_ref", payments.c.invoice_ref)

reconciliation_runs = Table(
    "reconciliation_runs",
    metadata,
    Column("run_id", Integer, primary_key=True, autoincrement=True),
    Column("triggered_by", Integer, ForeignKey("users.user_id"), nullable=True),
    Column("started_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("finished_at", DateTime(timezone=True), nullable=True),
    Column("status", String(20), nullable=False, server_default="running"),
    Column("total_invoices", Integer, nullable=False, server_default="0"),
    Column("total_payments", Integer, nullable=False, server_default="0"),
    Column("matched_count", Integer, nullable=False, server_default="0"),
    Column("exception_count", Integer, nullable=False, server_default="0"),
    CheckConstraint("status IN ('running', 'completed', 'failed')", name="run_status_allowed"),
)

reconciliation_matches = Table(
    "reconciliation_matches",
    metadata,
    Column("match_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", Integer, ForeignKey("reconciliation_runs.run_id"), nullable=True),
    Column("invoice_id", String(20), ForeignKey("invoices.invoice_id"), nullable=False),
    Column("payment_id", String(20), ForeignKey("payments.payment_id"), nullable=False),
    Column("match_type", String(20), nullable=False),
    Column("matched_amount", Numeric(12, 2, asdecimal=False), nullable=False),
    Column("confidence", Numeric(5, 4, asdecimal=False), nullable=False, server_default="1.0"),
    Column("created_by", Integer, ForeignKey("users.user_id"), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("match_type IN ('exact', 'normalised', 'manual', 'partial')", name="match_type_allowed"),
)
Index("ix_reconciliation_matches_invoice_id", reconciliation_matches.c.invoice_id)
Index("ix_reconciliation_matches_payment_id", reconciliation_matches.c.payment_id)

exceptions = Table(
    "exceptions",
    metadata,
    Column("exception_id", Integer, primary_key=True, autoincrement=True),
    Column("run_id", Integer, ForeignKey("reconciliation_runs.run_id"), nullable=True),
    Column("category", String(30), nullable=False),
    Column("severity", String(20), nullable=False, server_default="medium"),
    Column("status", String(20), nullable=False, server_default="open"),
    Column("invoice_id", String(20), ForeignKey("invoices.invoice_id"), nullable=True),
    Column("payment_id", String(20), ForeignKey("payments.payment_id"), nullable=True),
    Column("detail", Text, nullable=False),
    Column("resolution_note", Text, nullable=True),
    Column("assigned_to", Integer, ForeignKey("users.user_id"), nullable=True),
    Column("resolved_by", Integer, ForeignKey("users.user_id"), nullable=True),
    Column("resolved_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "category IN ('missing_payment', 'unknown_reference', 'reference_format', "
        "'value_mismatch', 'duplicate', 'name_mismatch')",
        name="exception_category_allowed",
    ),
    CheckConstraint("severity IN ('low', 'medium', 'high')", name="exception_severity_allowed"),
    CheckConstraint("status IN ('open', 'under_review', 'resolved', 'dismissed')", name="exception_status_allowed"),
)
Index("ix_exceptions_status_category", exceptions.c.status, exceptions.c.category)

audit_logs = Table(
    "audit_logs",
    metadata,
    Column("log_id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.user_id"), nullable=True),
    Column("action", String(50), nullable=False),
    Column("entity_type", String(50), nullable=False),
    Column("entity_id", String(50), nullable=False),
    Column("summary", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
Index("ix_audit_logs_entity", audit_logs.c.entity_type, audit_logs.c.entity_id)

quarantine_records = Table(
    "quarantine_records",
    metadata,
    Column("quarantine_id", Integer, primary_key=True, autoincrement=True),
    Column("source_type", String(20), nullable=False),
    Column("batch_id", String(64), nullable=False),
    Column("raw_payload", Text, nullable=False),
    Column("errors", Text, nullable=False),
    Column("status", String(20), nullable=False, server_default="pending"),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("source_type IN ('invoice', 'payment')", name="quarantine_source_allowed"),
    CheckConstraint("status IN ('pending', 'reprocessed', 'discarded')", name="quarantine_status_allowed"),
)

assistant_messages = Table(
    "assistant_messages",
    metadata,
    Column("message_id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.user_id"), nullable=False),
    Column("role", String(20), nullable=False),
    Column("content", Text, nullable=False),
    Column("meta_json", Text, nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint("role IN ('user', 'assistant')", name="assistant_role_allowed"),
)
Index("ix_assistant_messages_user_id_message_id", assistant_messages.c.user_id, assistant_messages.c.message_id)

# Human-in-the-loop: AI agents may only *draft* actions here. Nothing touches the ledger until a clerk/admin approves.
agent_proposals = Table(
    "agent_proposals",
    metadata,
    Column("proposal_id", Integer, primary_key=True, autoincrement=True),
    Column("proposal_type", String(30), nullable=False),
    Column("status", String(20), nullable=False, server_default="pending"),
    Column("target_entity_type", String(30), nullable=False),
    Column("target_entity_id", String(50), nullable=False),
    Column("payload_json", Text, nullable=False),
    Column("rationale", Text, nullable=False),
    Column("created_by_agent", String(60), nullable=False),
    Column("reviewed_by", Integer, ForeignKey("users.user_id"), nullable=True),
    Column("reviewed_at", DateTime(timezone=True), nullable=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    CheckConstraint(
        "proposal_type IN ('resolve_exception', 'manual_match', 'vendor_followup')",
        name="proposal_type_allowed",
    ),
    CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="proposal_status_allowed"),
)
Index("ix_agent_proposals_status_created_at", agent_proposals.c.status, agent_proposals.c.created_at)
# At most ONE pending proposal per (type, target): enforced by the database, so a race between two
# agents drafting the same action cannot create duplicates (partial unique index, SQLite + PostgreSQL).
Index(
    "uq_agent_proposals_pending_target",
    agent_proposals.c.proposal_type,
    agent_proposals.c.target_entity_type,
    agent_proposals.c.target_entity_id,
    unique=True,
    sqlite_where=text("status = 'pending'"),
    postgresql_where=text("status = 'pending'"),
)

# Derived RAG corpus for the assistant: one row per vendor / invoice / payment / exception / source / sync run.
# Safe to delete and rebuild at any time (it is computed from the ledger); content_hash lets a re-index
# embed only the rows whose text actually changed.
rag_documents = Table(
    "rag_documents",
    metadata,
    Column("doc_key", String(80), primary_key=True),
    Column("kind", String(20), nullable=False),
    Column("text", Text, nullable=False),
    Column("content_hash", String(64), nullable=False),
    Column("embedding", LargeBinary, nullable=False),
    Column("embedder", String(80), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
Index("ix_rag_documents_kind", rag_documents.c.kind)


def show_sql(dialect_name: str = "sqlite") -> str:
    """Render CREATE TABLE and CREATE INDEX statements for SQLite or PostgreSQL."""
    if dialect_name == "postgresql":
        from sqlalchemy.dialects import postgresql as dialect_module
    else:
        from sqlalchemy.dialects import sqlite as dialect_module
    dialect = dialect_module.dialect()
    parts = [str(CreateTable(t).compile(dialect=dialect)).strip() + ";" for t in metadata.sorted_tables]
    for table in metadata.sorted_tables:
        parts += [str(CreateIndex(i).compile(dialect=dialect)).strip() + ";" for i in table.indexes]
    return "\n\n".join(parts)


if __name__ == "__main__":
    print(show_sql(sys.argv[1] if len(sys.argv) > 1 else "sqlite"))
