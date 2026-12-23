"""Add rag_documents: the embedded corpus the assistant retrieves synced data from.

Revision ID: m34ragdocs
Revises: m33proposals
Create Date: 2026-12-23
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "m34ragdocs"
down_revision: Union[str, Sequence[str], None] = "m33proposals"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Expand-only: a brand new, fully derived table. It can be dropped and rebuilt without data loss.
    op.create_table(
        "rag_documents",
        sa.Column("doc_key", sa.String(length=80), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("embedding", sa.LargeBinary(), nullable=False),
        sa.Column("embedder", sa.String(length=80), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("doc_key", name="pk_rag_documents"),
    )
    op.create_index("ix_rag_documents_kind", "rag_documents", ["kind"])


def downgrade() -> None:
    op.drop_index("ix_rag_documents_kind", table_name="rag_documents")
    op.drop_table("rag_documents")
