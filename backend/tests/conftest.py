"""Shared pytest fixtures providing an isolated SQLite database and TestClient."""
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import Engine

from app.core.database import get_engine
from app.db.schema import metadata
from app.db.seed import seed_initial_users
from app.main import create_app


@pytest.fixture(autouse=True)
def _offline_ai(monkeypatch) -> None:
    """Tests never call a real LLM or embedding API, whatever a developer put in their local .env."""
    monkeypatch.setenv("LLM_PROVIDER", "offline")
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hashing")


@pytest.fixture(autouse=True)
def _isolated_chroma(tmp_path, monkeypatch) -> None:
    """Every test gets its own Chroma folder, so tests never touch (or share) the real database/chroma."""
    monkeypatch.setenv("RAG_CHROMA_DIR", str(tmp_path / "chroma"))


@pytest.fixture()
def db_engine(tmp_path, monkeypatch) -> Generator[Engine, None, None]:
    """Create a fresh per-test SQLite database with the full schema applied."""
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-with-at-least-thirty-two-characters")
    db_file = tmp_path / "test.db"
    engine = get_engine(f"sqlite:///{db_file.as_posix()}")
    metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def client(db_engine: Engine) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by the isolated per-test database."""
    app = create_app(engine=db_engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def seeded_tokens(client: TestClient, db_engine: Engine) -> dict[str, dict[str, str]]:
    """Seed viewer/clerk/admin users and return Bearer auth headers per role."""
    seed_initial_users(db_engine)
    headers: dict[str, dict[str, str]] = {}
    for username, password in (
        ("viewer", "ViewerPass123!"),
        ("clerk", "ClerkPass123!"),
        ("admin", "AdminPass123!"),
    ):
        res = client.post(
            "/api/v1/auth/login",
            json={"username_or_email": username, "password": password},
        )
        assert res.status_code == 200
        token = res.json()["access_token"]
        headers[username] = {"Authorization": f"Bearer {token}"}
    return headers
