"""Add agent_proposals table for human-in-the-loop AI actions.

Revision ID: m33proposals
Revises: m32prematch
Create Date: 2026-12-22
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "m33proposals"
down_revision: Union[str, Sequence[str], None] = "m32prematch"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Expand-only: a brand new table, nothing existing is altered.
    op.create_table(
        "agent_proposals",
        sa.Column("proposal_id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("proposal_type", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("target_entity_type", sa.String(length=30), nullable=False),
        sa.Column("target_entity_id", sa.String(length=50), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("created_by_agent", sa.String(length=60), nullable=False),
        sa.Column("reviewed_by", sa.Integer(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "proposal_type IN ('resolve_exception', 'manual_match', 'vendor_followup')",
            name="ck_agent_proposals_proposal_type_allowed",
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_agent_proposals_proposal_status_allowed",
        ),
        sa.ForeignKeyConstraint(["reviewed_by"], ["users.user_id"], name="fk_agent_proposals_reviewed_by"),
        sa.PrimaryKeyConstraint("proposal_id", name="pk_agent_proposals"),
    )
    op.create_index("ix_agent_proposals_status_created_at", "agent_proposals", ["status", "created_at"])
    # One pending proposal per (type, target); a partial unique index works on SQLite and PostgreSQL.
    op.create_index(
        "uq_agent_proposals_pending_target",
        "agent_proposals",
        ["proposal_type", "target_entity_type", "target_entity_id"],
        unique=True,
        sqlite_where=sa.text("status = 'pending'"),
        postgresql_where=sa.text("status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index("uq_agent_proposals_pending_target", table_name="agent_proposals")
    op.drop_index("ix_agent_proposals_status_created_at", table_name="agent_proposals")
    op.drop_table("agent_proposals")
