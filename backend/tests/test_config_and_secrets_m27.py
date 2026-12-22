"""Tests for Module 27 hardened config, secret files, least-privilege DB roles, and IAM policy."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core import config
from app.db.roles import GRANTS

IAM_POLICY = Path(__file__).resolve().parents[2] / "deploy" / "iam" / "api-runtime-policy.json"
GOOD_SECRET = "s" * 40
PG_URL = "postgresql://app_rw:secret-pass@db:5432/reconcile_db"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for var in (
        "APP_ENV",
        "DATABASE_URL",
        "DB_HOST",
        "DB_PORT",
        "DB_NAME",
        "DB_USER",
        "DB_PASSWORD",
        "DB_PASSWORD_FILE",
        "JWT_SECRET",
        "JWT_SECRET_FILE",
        "LOG_LEVEL",
        "DEBUG",
        "CORS_ORIGINS",
    ):
        monkeypatch.delenv(var, raising=False)


def test_read_secret_prefers_file_and_errors_when_missing(monkeypatch, tmp_path: Path):
    secret_file = tmp_path / "jwt.txt"
    secret_file.write_text(GOOD_SECRET + "\n", encoding="utf-8")
    monkeypatch.setenv("JWT_SECRET", "env-value-should-lose-to-file-1234567890")
    monkeypatch.setenv("JWT_SECRET_FILE", str(secret_file))
    assert config.read_secret("JWT_SECRET") == GOOD_SECRET

    monkeypatch.setenv("JWT_SECRET_FILE", str(tmp_path / "missing.txt"))
    with pytest.raises(config.SettingsError, match="JWT_SECRET_FILE"):
        config.read_secret("JWT_SECRET")


def test_build_database_url_and_masking(monkeypatch, tmp_path: Path):
    pw_file = tmp_path / "db.txt"
    pw_file.write_text("p@ss/word\n", encoding="utf-8")
    monkeypatch.setenv("DB_HOST", "db")
    monkeypatch.setenv("DB_USER", "app_rw")
    monkeypatch.setenv("DB_PASSWORD_FILE", str(pw_file))
    built = config.build_database_url()
    assert built == "postgresql://app_rw:p%40ss%2Fword@db:5432/reconcile_db"
    assert "p%40ss" not in config.mask_url(built)


def test_staging_and_prod_refuse_unsafe_settings(monkeypatch):
    monkeypatch.setenv("APP_ENV", "prod")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///local.db")
    monkeypatch.setenv("JWT_SECRET", "too-short")
    monkeypatch.setenv("DEBUG", "true")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    with pytest.raises(config.SettingsError) as exc:
        config.get_settings()
    msg = str(exc.value)
    assert "PostgreSQL" in msg
    assert "JWT_SECRET" in msg
    assert "DEBUG" in msg
    assert "CORS_ORIGINS" in msg


def test_valid_staging_settings_mask_secrets_in_summary(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    monkeypatch.setenv("JWT_SECRET", GOOD_SECRET)
    settings = config.get_settings()
    rendered = settings.summary() + repr(settings)
    assert "secret-pass" not in rendered and GOOD_SECRET not in rendered


def test_db_roles_keep_audit_logs_append_only_and_forbid_ddl():
    joined = "\n".join(GRANTS)
    assert "DROP " not in joined and "ALTER " not in joined and "TRUNCATE " not in joined
    audit_stmt = next(stmt for stmt in GRANTS if "audit_logs" in stmt)
    assert "UPDATE" not in audit_stmt and "DELETE" not in audit_stmt
    assert "SELECT, INSERT" in audit_stmt


def test_iam_policy_is_least_privilege():
    policy = json.loads(IAM_POLICY.read_text(encoding="utf-8"))
    for stmt in policy["Statement"]:
        assert stmt.get("Sid")
        actions = stmt["Action"]
        resources = stmt["Resource"]
        assert all(a != "*" and not a.endswith(":*") and not a.lower().startswith("iam:") for a in actions)
        assert all(r != "*" for r in resources)
