"""SQL repository for immutable audit log entries."""
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.engine import Engine

from app.db.schema import audit_logs, users


class AuditRepository:
    """Data access layer for audit_logs."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def log(
        self,
        *,
        user_id: int | None,
        action: str,
        entity_type: str,
        entity_id: str,
        summary: str,
    ) -> dict[str, Any]:
        stmt = (
            insert(audit_logs)
            .values(
                user_id=user_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                summary=summary,
                created_at=datetime.now(timezone.utc),
            )
            .returning(audit_logs)
        )
        with self.engine.begin() as conn:
            row = conn.execute(stmt).mappings().one()
        return dict(row)

    def list_recent(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        query = (
            select(
                audit_logs.c.log_id,
                audit_logs.c.user_id,
                users.c.username.label("actor_username"),
                audit_logs.c.action,
                audit_logs.c.entity_type,
                audit_logs.c.entity_id,
                audit_logs.c.summary,
                audit_logs.c.created_at,
            )
            .outerjoin(users, users.c.user_id == audit_logs.c.user_id)
            .order_by(audit_logs.c.log_id.desc())
            .limit(limit)
            .offset(offset)
        )
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(query).mappings()]
