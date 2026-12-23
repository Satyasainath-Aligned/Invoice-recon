"""SQL repository for human-in-the-loop agent proposals."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.db.schema import agent_proposals, users

STATUSES = ("pending", "approved", "rejected")


class DuplicatePendingProposal(Exception):
    """Raised when a pending proposal already exists for the same (type, target)."""

    def __init__(self, existing_id: int | None):
        super().__init__("A pending proposal already exists for this target")
        self.existing_id = existing_id


def _row_to_dict(row: Any) -> dict[str, Any]:
    data = dict(row)
    try:
        data["payload"] = json.loads(data.pop("payload_json"))
    except (TypeError, ValueError):
        data["payload"] = {}
    return data


class ProposalRepository:
    """Data access layer for agent_proposals (drafts, approvals, rejections)."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def _base_select(self):
        return select(
            agent_proposals,
            users.c.username.label("reviewed_by_username"),
        ).outerjoin(users, users.c.user_id == agent_proposals.c.reviewed_by)

    def create(
        self,
        *,
        proposal_type: str,
        target_entity_type: str,
        target_entity_id: str,
        payload: dict[str, Any],
        rationale: str,
        created_by_agent: str,
    ) -> dict[str, Any]:
        """Insert a `pending` draft. The partial unique index rejects a second pending draft per target."""
        try:
            with self.engine.begin() as conn:
                new_id = conn.execute(
                    insert(agent_proposals)
                    .values(
                        proposal_type=proposal_type,
                        status="pending",
                        target_entity_type=target_entity_type,
                        target_entity_id=target_entity_id,
                        payload_json=json.dumps(payload, sort_keys=True),
                        rationale=rationale,
                        created_by_agent=created_by_agent,
                        created_at=datetime.now(timezone.utc),
                    )
                    .returning(agent_proposals.c.proposal_id)
                ).scalar_one()
        except IntegrityError:
            existing = self.find_pending(proposal_type, target_entity_type, target_entity_id)
            if existing is None:  # some other constraint failed; do not mask it as a duplicate
                raise
            raise DuplicatePendingProposal(existing) from None
        created = self.get(int(new_id))
        assert created is not None
        return created

    def get(self, proposal_id: int) -> dict[str, Any] | None:
        query = self._base_select().where(agent_proposals.c.proposal_id == proposal_id)
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return _row_to_dict(row) if row is not None else None

    def find_pending(self, proposal_type: str, target_entity_type: str, target_entity_id: str) -> int | None:
        query = select(agent_proposals.c.proposal_id).where(
            agent_proposals.c.status == "pending",
            agent_proposals.c.proposal_type == proposal_type,
            agent_proposals.c.target_entity_type == target_entity_type,
            agent_proposals.c.target_entity_id == target_entity_id,
        )
        with self.engine.connect() as conn:
            value = conn.execute(query).scalar_one_or_none()
        return int(value) if value is not None else None

    def list(
        self,
        *,
        status: str | None = None,
        proposal_type: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        query = self._base_select().order_by(agent_proposals.c.proposal_id.desc()).limit(limit)
        if status is not None:
            query = query.where(agent_proposals.c.status == status)
        if proposal_type is not None:
            query = query.where(agent_proposals.c.proposal_type == proposal_type)
        with self.engine.connect() as conn:
            return [_row_to_dict(row) for row in conn.execute(query).mappings()]

    def counts(self) -> dict[str, int]:
        query = select(agent_proposals.c.status, func.count().label("cnt")).group_by(agent_proposals.c.status)
        with self.engine.connect() as conn:
            found = {row["status"]: int(row["cnt"]) for row in conn.execute(query).mappings()}
        return {status: found.get(status, 0) for status in STATUSES}

    def review(self, proposal_id: int, *, new_status: str, reviewer_id: int | None) -> bool:
        """Compare-and-set `pending` -> approved/rejected. Returns True only for the single winner.

        The `WHERE status = 'pending'` guard makes concurrent approvals safe: exactly one caller flips the
        row; every other caller sees rowcount 0 and must answer 409.
        """
        if new_status not in ("approved", "rejected"):
            raise ValueError(f"Cannot review into status {new_status!r}")
        with self.engine.begin() as conn:
            result = conn.execute(
                update(agent_proposals)
                .where(agent_proposals.c.proposal_id == proposal_id, agent_proposals.c.status == "pending")
                .values(status=new_status, reviewed_by=reviewer_id, reviewed_at=datetime.now(timezone.utc))
            )
        return result.rowcount == 1

    def release_review(self, proposal_id: int, *, reviewer_id: int | None) -> bool:
        """Undo this reviewer's claim (used only when executing the approved action failed)."""
        with self.engine.begin() as conn:
            result = conn.execute(
                update(agent_proposals)
                .where(
                    agent_proposals.c.proposal_id == proposal_id,
                    agent_proposals.c.status == "approved",
                    agent_proposals.c.reviewed_by == reviewer_id,
                )
                .values(status="pending", reviewed_by=None, reviewed_at=None)
            )
        return result.rowcount == 1
