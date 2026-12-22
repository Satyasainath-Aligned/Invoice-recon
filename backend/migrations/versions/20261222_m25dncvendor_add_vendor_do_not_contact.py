"""Add nullable do_not_contact flag to vendors (expand step, Module 25).

Revision ID: m25dncvendor
Revises: 1be8df1b562e
Create Date: 2026-12-22
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "m25dncvendor"
down_revision: Union[str, Sequence[str], None] = "1be8df1b562e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("vendors", sa.Column("do_not_contact", sa.Boolean(), nullable=True, server_default=sa.text("0")))


def downgrade() -> None:
    op.drop_column("vendors", "do_not_contact")
