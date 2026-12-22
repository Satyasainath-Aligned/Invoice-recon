"""Tests for Phase 5: model registry, restore verification, runbook, and container hygiene."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from app.core.ml_bridge import ensure_ml_on_path
from app.core.recovery import RECONFLOW_TABLES, compare_table_snapshots, rpo_minutes

ensure_ml_on_path()
from recon_ml.registry import Registry, decide_challenger

APP_ROOT = Path(__file__).resolve().parents[2]


def test_model_registry_promote_rollback_and_tamper_detection(tmp_path: Path):
    reg = Registry(tmp_path / "models")
    v1 = reg.register("risk", {"w": [1.0]}, {"acc": 0.78}, "weeks 1-2", stage="production")
    v2 = reg.register("risk", {"w": [2.0]}, {"acc": 0.86}, "weeks 3-4")
    assert (v1, v2) == (1, 2)

    reg.promote("risk", 2)
    assert {e["version"]: e["stage"] for e in reg.versions("risk")} == {1: "archived", 2: "production"}
    entry, model = reg.get("risk")
    assert entry["version"] == 2 and model == {"w": [2.0]} and "promoted" in entry

    # Rollback to v1
    reg.promote("risk", 1)
    assert {e["version"]: e["stage"] for e in reg.versions("risk")} == {1: "production", 2: "archived"}

    with pytest.raises(LookupError):
        reg.promote("risk", 99)

    # Tampered model artifact is refused
    (tmp_path / "models" / "risk-v1.json").write_text('{"w": [999.0]}', encoding="utf-8")
    with pytest.raises(ValueError):
        reg.get("risk")


@pytest.mark.parametrize(
    "champ, chall, agree, expected",
    [(0.70, 0.71, 0.95, "keep"), (0.70, 0.79, 0.90, "promote"), (0.70, 0.79, 0.60, "review"), (0.80, 0.75, 0.99, "keep")],
)
def test_decide_challenger_gates(champ: float, chall: float, agree: float, expected: str):
    assert decide_challenger(champ, chall, agree) == expected


def test_recovery_compare_and_rpo():
    assert "audit_logs" in RECONFLOW_TABLES and "invoices" in RECONFLOW_TABLES
    src = {"invoices": (30, "aaa"), "vendors": (6, "bbb")}
    assert compare_table_snapshots(src, dict(src)) == []
    assert compare_table_snapshots(src, {"invoices": (30, "aaa")}) == ["vendors: missing"]
    assert compare_table_snapshots(src, {"invoices": (29, "zzz"), "vendors": (6, "bbb")}) == [
        "invoices: 30 rows, restored 29"
    ]
    assert compare_table_snapshots(src, {"invoices": (30, "ccc"), "vendors": (6, "bbb")}) == [
        "invoices: rows differ"
    ]
    assert compare_table_snapshots(src, {**src, "tmp": (1, "x")}) == ["tmp: not in the source"]

    backups = [datetime(2026, 12, 21, 2, 0), datetime(2026, 12, 22, 2, 0)]
    assert rpo_minutes(backups, datetime(2026, 12, 22, 10, 30)) == 510.0
    with pytest.raises(ValueError):
        rpo_minutes(backups, datetime(2026, 12, 20, 9, 0))


def test_runbook_covers_required_sections():
    text = (APP_ROOT / "docs" / "observability" / "runbook.md").read_text(encoding="utf-8")
    for section in ("high-error-rate", "slow-requests", "rollback-release", "restore-data"):
        assert f"## {section}" in text
    assert "TODO" not in text


def test_docker_and_compose_hardening_static():
    df = (APP_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "AS build" in df and "AS runtime" in df
    assert "USER app" in df and "HEALTHCHECK" in df
    assert ":latest" not in df

    ignore = {line.strip() for line in (APP_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()}
    assert {".env", ".git", ".venv", "secrets", "logs"} <= ignore

    compose_raw = (APP_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert not re.search(r"^\s*\w*(PASSWORD|SECRET)\w*\s*:\s*(?!['\"]?\$\{)\S", compose_raw, re.M)
    compose = yaml.safe_load(compose_raw)
    assert {"db", "migrate", "api", "frontend"} <= set(compose["services"])
    assert compose["networks"]["backend"]["internal"] is True
    assert "ports" not in compose["services"]["db"]
    assert compose["services"]["migrate"]["depends_on"]["db"]["condition"] == "service_healthy"
    assert compose["services"]["api"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
