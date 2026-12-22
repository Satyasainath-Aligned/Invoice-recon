"""Add assistant_messages table for per-user PII-redacted chat history.

Revision ID: m31chathist
Revises: m25dncvendor
Create Date: 2026-12-22
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "m31chathist"
down_revision: Union[str, Sequence[str], None] = "m25dncvendor"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assistant_messages",
        sa.Column("message_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("meta_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("role IN ('user', 'assistant')", name="ck_assistant_messages_assistant_role_allowed"),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], name="fk_assistant_messages_user_id"),
        sa.PrimaryKeyConstraint("message_id", name="pk_assistant_messages"),
    )
    op.create_index(
        "ix_assistant_messages_user_id_message_id",
        "assistant_messages",
        ["user_id", "message_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_assistant_messages_user_id_message_id", table_name="assistant_messages")
    op.drop_table("assistant_messages")
