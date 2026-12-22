"""SQL repository for per-user AI assistant chat history (PII-redacted)."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import delete, insert, select
from sqlalchemy.engine import Engine

from app.db.schema import assistant_messages


class AssistantRepository:
    """Data access layer for persisted assistant conversation messages."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def append(
        self,
        user_id: int,
        role: str,
        content: str,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        meta_json = json.dumps(meta) if meta is not None else None
        with self.engine.begin() as conn:
            result = conn.execute(
                insert(assistant_messages).values(
                    user_id=user_id,
                    role=role,
                    content=content,
                    meta_json=meta_json,
                )
            )
            message_id = int(result.inserted_primary_key[0])
            row = conn.execute(
                select(assistant_messages).where(assistant_messages.c.message_id == message_id)
            ).mappings().one()
        return self._format(row)

    def list_for_user(self, user_id: int, limit: int = 50) -> list[dict[str, Any]]:
        """Return the most recent `limit` messages for a user, ordered oldest to newest."""
        query = (
            select(assistant_messages)
            .where(assistant_messages.c.user_id == user_id)
            .order_by(assistant_messages.c.message_id.desc())
            .limit(limit)
        )
        with self.engine.connect() as conn:
            rows = conn.execute(query).mappings().all()
        return [self._format(r) for r in reversed(rows)]

    def clear_for_user(self, user_id: int) -> int:
        with self.engine.begin() as conn:
            result = conn.execute(
                delete(assistant_messages).where(assistant_messages.c.user_id == user_id)
            )
        return int(result.rowcount or 0)

    @staticmethod
    def _format(row: Any) -> dict[str, Any]:
        meta = json.loads(row["meta_json"]) if row["meta_json"] else None
        return {
            "message_id": int(row["message_id"]),
            "role": row["role"],
            "content": row["content"],
            "meta": meta,
            "created_at": str(row["created_at"]),
        }
