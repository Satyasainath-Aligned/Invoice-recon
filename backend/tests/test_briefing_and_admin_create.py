import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.security import hash_password
from app.db.schema import metadata
from app.main import create_app

PASSWORD = "StrongPass123!"
NEW_USER = {
    "username": "newclerk",
    "email": "newclerk@reconcile.local",
    "full_name": "New Clerk",
    "password": PASSWORD,
}


@pytest.fixture
def client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    metadata.create_all(engine)
    app = create_app(engine)
    for role in ("admin", "clerk", "viewer"):
        app.state.user_repo.create(
            username=role,
            email=f"{role}@reconcile.local",
            full_name=role.title(),
            password_hash=hash_password(PASSWORD),
            role=role,
            is_active=True,
        )
    yield TestClient(app)
    engine.dispose()


def auth(client, username):
    res = client.post("/api/v1/auth/login", json={"username_or_email": username, "password": PASSWORD})
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def create(client, headers=None, **changes):
    body = {**NEW_USER, "role": "clerk", **changes}
    return client.post("/api/v1/auth/users", json=body, headers=headers)


def test_requires_login(client):
    assert create(client).status_code == 401


@pytest.mark.parametrize("username", ["viewer", "clerk"])
def test_non_admin_forbidden(client, username):
    assert create(client, auth(client, username)).status_code == 403


def test_admin_creates_user_and_audits(client):
    headers = auth(client, "admin")
    res = create(client, headers)
    assert res.status_code == 201
    assert res.json()["role"] == "clerk"
    logs = client.app.state.audit_repo.list_recent()
    assert any(log["action"] == "create_user" for log in logs)
    assert create(client, headers).status_code == 409


def test_short_password_rejected(client):
    assert create(client, auth(client, "admin"), password="short").status_code == 422


def test_register_is_viewer_only(client):
    assert client.post("/api/v1/auth/register", json={**NEW_USER, "role": "admin"}).status_code == 422
    res = client.post("/api/v1/auth/register", json=NEW_USER)
    assert res.json()["role"] == "viewer"

def test_briefing_matches_dashboard(client):
    assert client.get("/api/v1/briefing/daily").status_code == 401
    headers = auth(client, "viewer")
    res = client.get("/api/v1/briefing/daily", headers=headers)
    assert res.status_code == 200
    summary = client.get("/api/v1/dashboard/summary", headers=headers).json()
    assert f"Total invoices: {summary['total_invoices']}" in res.json()["highlights"]


def test_briefing_reports_model_status(client, tmp_path, monkeypatch):
    model_path = tmp_path / "final.joblib"
    monkeypatch.setenv("MODEL_PATH", str(model_path))
    headers = auth(client, "viewer")

    res = client.get("/api/v1/briefing/daily", headers=headers)
    assert "ML risk model: not deployed (rule-based only)" in res.json()["highlights"]

    model_path.write_bytes(b"placeholder")
    (tmp_path / "champion.json").write_text('{"champion": "test_model"}', encoding="utf-8")
    res = client.get("/api/v1/briefing/daily", headers=headers)
    assert "ML risk model: deployed (test_model)" in res.json()["highlights"]
