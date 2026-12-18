"""Phase 1 tests: health, registration, login, JWT validation, and RBAC."""
from datetime import timedelta

from app.core.security import create_access_token, hash_password
from app.db.seed import seed_initial_users
from app.repositories.user_repo import UserRepository


def _register_user(client, username="alice", email="alice@example.com", full_name="Alice Vance", password="Password123!"):
    return client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "full_name": full_name,
            "password": password,
        },
    )


def test_health_and_ready(client):
    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json() == {"status": "ok"}

    ready_res = client.get("/ready")
    assert ready_res.status_code == 200
    assert ready_res.json() == {"status": "ready", "database": "ok"}


def test_register_creates_viewer_and_prevents_role_escalation(client):
    res = _register_user(client)
    assert res.status_code == 201
    body = res.json()
    assert body["username"] == "alice"
    assert body["email"] == "alice@example.com"
    assert body["role"] == "viewer"
    assert body["is_active"] is True
    assert "password_hash" not in body

    # Client cannot pass an extra 'role' field
    escalate = client.post(
        "/api/v1/auth/register",
        json={
            "username": "mallory",
            "email": "mallory@example.com",
            "full_name": "Mallory",
            "password": "Password123!",
            "role": "admin",
        },
    )
    assert escalate.status_code == 422
    err = escalate.json()["error"]
    assert err["code"] == "validation_error"
    assert any("role" in d["field"] for d in err["details"])


def test_register_rejects_duplicate_username_and_email(client):
    assert _register_user(client, username="alice", email="alice@example.com").status_code == 201

    dup_user = _register_user(client, username="ALICE", email="other@example.com")
    assert dup_user.status_code == 409
    assert dup_user.json()["error"]["code"] == "conflict"

    dup_email = _register_user(client, username="alice2", email="ALICE@EXAMPLE.COM")
    assert dup_email.status_code == 409
    assert dup_email.json()["error"]["code"] == "conflict"


def test_login_with_username_or_email_and_oauth2_form(client):
    _register_user(client, username="bob", email="bob@example.com", password="SecretPass1!")

    # Login by username
    res_user = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "bob", "password": "SecretPass1!"},
    )
    assert res_user.status_code == 200
    token = res_user.json()["access_token"]
    assert res_user.json()["token_type"] == "bearer"
    assert res_user.json()["user"]["username"] == "bob"

    # Login by email
    res_email = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "bob@example.com", "password": "SecretPass1!"},
    )
    assert res_email.status_code == 200

    # OAuth2 form login
    res_form = client.post(
        "/api/v1/auth/token",
        data={"username": "bob", "password": "SecretPass1!"},
    )
    assert res_form.status_code == 200

    # Authenticated /me
    me_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_res.status_code == 200
    assert me_res.json()["username"] == "bob"

    # Wrong password
    bad_res = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "bob", "password": "WrongPassword!"},
    )
    assert bad_res.status_code == 401
    assert bad_res.json()["error"]["code"] == "unauthorized"


def test_me_requires_valid_and_unexpired_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401

    invalid = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "unauthorized"

    _register_user(client, username="charlie", email="charlie@example.com")
    login_res = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "charlie", "password": "Password123!"},
    )
    user = login_res.json()["user"]
    expired_token, _ = create_access_token(user, expires_minutes=-1)
    expired_res = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert expired_res.status_code == 401
    assert expired_res.json()["error"]["message"] == "Token expired"


def test_admin_rbac_role_and_status_management(client, db_engine):
    seed_initial_users(db_engine)
    # Seed is idempotent
    assert seed_initial_users(db_engine) == 0

    viewer_token = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "viewer", "password": "ViewerPass123!"},
    ).json()["access_token"]
    admin_login = client.post(
        "/api/v1/auth/login",
        json={"username_or_email": "admin", "password": "AdminPass123!"},
    ).json()
    admin_token = admin_login["access_token"]
    admin_id = admin_login["user"]["user_id"]

    # Viewer cannot list users
    forbidden = client.get("/api/v1/auth/users", headers={"Authorization": f"Bearer {viewer_token}"})
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "forbidden"

    # Admin lists users
    users_res = client.get("/api/v1/auth/users", headers={"Authorization": f"Bearer {admin_token}"})
    assert users_res.status_code == 200
    users = users_res.json()
    assert len(users) == 3
    viewer_id = next(u["user_id"] for u in users if u["username"] == "viewer")

    # Promote viewer to clerk
    promote = client.patch(
        f"/api/v1/auth/users/{viewer_id}/role",
        json={"role": "clerk"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert promote.status_code == 200
    assert promote.json()["role"] == "clerk"

    # Deactivate viewer; existing token & future login are rejected
    deactivate = client.patch(
        f"/api/v1/auth/users/{viewer_id}/status",
        json={"is_active": False},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["is_active"] is False

    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {viewer_token}"}).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"username_or_email": "viewer", "password": "ViewerPass123!"},
        ).status_code
        == 401
    )

    # Admin cannot demote or deactivate themselves
    assert (
        client.patch(
            f"/api/v1/auth/users/{admin_id}/role",
            json={"role": "viewer"},
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 400
    )
    assert (
        client.patch(
            f"/api/v1/auth/users/{admin_id}/status",
            json={"is_active": False},
            headers={"Authorization": f"Bearer {admin_token}"},
        ).status_code
        == 400
    )
