"""SQLAlchemy database engine and dialect configuration."""
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine

from app.core.config import get_settings


def database_url() -> str:
    """Return the normalized database URL (ensuring psycopg3 driver for PostgreSQL)."""
    url = get_settings().database_url
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_engine(url: str | None = None) -> Engine:
    """Create a SQLAlchemy Engine with SQLite foreign-key enforcement enabled."""
    target_url = url or database_url()
    if target_url.startswith("postgresql://"):
        target_url = "postgresql+psycopg://" + target_url[len("postgresql://"):]

    connect_args: dict = {}
    if target_url.startswith("sqlite:///"):
        connect_args["check_same_thread"] = False
        if target_url != "sqlite:///:memory:":
            db_path = target_url[len("sqlite:///"):]
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(target_url, connect_args=connect_args, future=True)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def _enable_sqlite_fk(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")
    return engine


def check_database(engine: Engine) -> bool:
    """Verify the database responds to a lightweight SELECT 1 query."""
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return True
