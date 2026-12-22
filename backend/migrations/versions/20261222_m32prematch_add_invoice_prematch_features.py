"""Add nullable pre-match invoice features for risk modeling.

Revision ID: m32prematch
Revises: m31chathist
Create Date: 2026-12-22
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "m32prematch"
down_revision: Union[str, Sequence[str], None] = "m31chathist"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("invoices", sa.Column("received_on", sa.Date(), nullable=True))
    op.add_column("invoices", sa.Column("po_number", sa.String(length=50), nullable=True))
    op.add_column("invoices", sa.Column("has_po", sa.Boolean(), nullable=True))
    op.add_column("invoices", sa.Column("line_count", sa.Integer(), nullable=True))
    op.add_column("invoices", sa.Column("origin", sa.String(length=50), nullable=True))


def downgrade() -> None:
    op.drop_column("invoices", "origin")
    op.drop_column("invoices", "line_count")
    op.drop_column("invoices", "has_po")
    op.drop_column("invoices", "po_number")
    op.drop_column("invoices", "received_on")
