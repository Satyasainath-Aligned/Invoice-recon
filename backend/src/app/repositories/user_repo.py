"""SQL repository for user accounts."""
from typing import Any

from sqlalchemy import insert, or_, select, update
from sqlalchemy.engine import Engine

from app.db.schema import users

PUBLIC_COLUMNS = (
    users.c.user_id,
    users.c.username,
    users.c.email,
    users.c.full_name,
    users.c.role,
    users.c.is_active,
    users.c.created_at,
)


class UserRepository:
    """Data access layer for the users table."""

    def __init__(self, engine: Engine):
        self.engine = engine

    def get_by_id(self, user_id: int) -> dict[str, Any] | None:
        query = select(*PUBLIC_COLUMNS).where(users.c.user_id == user_id)
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None

    def get_by_username(self, username: str) -> dict[str, Any] | None:
        query = select(*PUBLIC_COLUMNS).where(users.c.username == username.lower())
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None

    def get_by_email(self, email: str) -> dict[str, Any] | None:
        query = select(*PUBLIC_COLUMNS).where(users.c.email == email.lower())
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None

    def get_auth_record(self, username_or_email: str) -> dict[str, Any] | None:
        """Fetch full user record (including password_hash) for authentication."""
        identifier = username_or_email.strip().lower()
        query = select(users).where(
            or_(users.c.username == identifier, users.c.email == identifier)
        )
        with self.engine.connect() as conn:
            row = conn.execute(query).mappings().first()
        return dict(row) if row is not None else None

    def list_all(self) -> list[dict[str, Any]]:
        query = select(*PUBLIC_COLUMNS).order_by(users.c.user_id)
        with self.engine.connect() as conn:
            return [dict(row) for row in conn.execute(query).mappings()]

    def create(
        self,
        *,
        username: str,
        email: str,
        full_name: str,
        password_hash: str,
        role: str = "viewer",
        is_active: bool = True,
    ) -> dict[str, Any]:
        stmt = (
            insert(users)
            .values(
                username=username.lower(),
                email=email.lower(),
                full_name=full_name,
                password_hash=password_hash,
                role=role,
                is_active=is_active,
            )
            .returning(*PUBLIC_COLUMNS)
        )
        with self.engine.begin() as conn:
            row = conn.execute(stmt).mappings().one()
        return dict(row)

    def update_role(self, user_id: int, role: str) -> dict[str, Any] | None:
        with self.engine.begin() as conn:
            result = conn.execute(
                update(users).where(users.c.user_id == user_id).values(role=role)
            )
        if result.rowcount == 0:
            return None
        return self.get_by_id(user_id)

    def update_status(self, user_id: int, is_active: bool) -> dict[str, Any] | None:
        with self.engine.begin() as conn:
            result = conn.execute(
                update(users).where(users.c.user_id == user_id).values(is_active=is_active)
            )
        if result.rowcount == 0:
            return None
        return self.get_by_id(user_id)
