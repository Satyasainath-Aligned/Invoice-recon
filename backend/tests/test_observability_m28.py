"""Tests for Module 28 production observability and PSI drift monitoring in ReconFlow."""
from __future__ import annotations

import json
import logging
import random
import sys
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from app.core import observability
from app.core.ml_bridge import ensure_ml_on_path

ensure_ml_on_path()
from recon_ml.drift import drift_status, psi, summarize_feature_drift

ALERTS_FILE = Path(__file__).resolve().parents[2] / "deploy" / "observability" / "alerts.yml"


def _sample(seed: int, mean: float = 100.0, sd: float = 15.0, n: int = 1000) -> list[float]:
    rng = random.Random(seed)
    return [rng.gauss(mean, sd) for _ in range(n)]


def test_json_formatter_includes_required_fields_and_exception():
    record = logging.LogRecord("app.test", logging.WARNING, __file__, 1, "check %s", ("INV-001",), None)
    record.fields = {"route": "/api/v1/invoices", "status": 200}
    parsed = json.loads(observability.JsonFormatter().format(record))
    assert parsed["level"] == "WARNING"
    assert parsed["msg"] == "check INV-001"
    assert parsed["route"] == "/api/v1/invoices" and parsed["status"] == 200
    assert "+00:00" in parsed["ts"] or parsed["ts"].endswith("Z")
    assert {"service", "request_id", "trace_id"} <= set(parsed)

    try:
        1 / 0
    except ZeroDivisionError:
        err_rec = logging.LogRecord("app.test", logging.ERROR, __file__, 1, "boom", (), sys.exc_info())
    err_parsed = json.loads(observability.JsonFormatter().format(err_rec))
    assert "ZeroDivisionError" in err_parsed["exc"]


def test_request_id_echoed_metrics_use_route_templates_and_trace_logged(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
    capsys,
):
    observability.setup_logging()
    res = client.get(
        "/api/v1/invoices/INV-999",
        headers={**seeded_tokens["viewer"], "X-Request-ID": "trace-req-001"},
    )
    assert res.status_code == 404
    assert res.headers["X-Request-ID"] == "trace-req-001"

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    req_lines = [line for line in lines if line.get("msg") == "request"]
    assert req_lines
    assert req_lines[-1]["request_id"] == "trace-req-001"
    assert req_lines[-1]["status"] == 404
    assert len(req_lines[-1]["trace_id"]) == 32

    metrics_text = client.get("/metrics").text
    assert 'route="/invoices/{invoice_id}"' in metrics_text or 'route="/api/v1/invoices/{invoice_id}"' in metrics_text
    assert "INV-999" not in metrics_text
    assert 'route="/metrics"' not in metrics_text


def test_unmatched_route_shares_single_label(client: TestClient):
    client.get("/does-not-exist/abc")
    client.get("/does-not-exist/xyz")
    metrics_text = client.get("/metrics").text
    assert 'route="unmatched",status="404"} 2.0' in metrics_text


def test_alerts_yaml_valid_and_symptom_based():
    doc = yaml.safe_load(ALERTS_FILE.read_text(encoding="utf-8"))
    rules = [r for g in doc["groups"] for r in g["rules"]]
    names = {r["alert"] for r in rules}
    assert {"HighErrorRate", "SlowRequests"} <= names
    for rule in rules:
        assert rule["for"]
        assert rule["labels"]["severity"] in ("page", "ticket")
        assert rule["annotations"]["summary"]
        assert rule["annotations"]["runbook_url"]
        assert "rate(" in rule["expr"]


def test_drift_psi_and_feature_summary():
    ref = _sample(1)
    assert psi(ref, _sample(2)) < 0.05
    assert psi(ref, _sample(2, mean=135.0)) >= 0.25
    assert psi([], ref) == 0.0
    assert psi([5.0] * 50, [5.0] * 25) == pytest.approx(0.0, abs=1e-6)
    assert drift_status(0.05) == "OK"
    assert drift_status(0.15) == "WATCH"
    assert drift_status(0.30) == "ALERT"

    ref_rows = [{"amount": v, "days_to_due": 10} for v in ref]
    cur_rows = [{"amount": 0.0, "days_to_due": 10} for _ in range(200)]
    summary = summarize_feature_drift(ref_rows, cur_rows, ["amount", "days_to_due"])
    assert summary["amount"]["status"] == "ALERT"
    assert summary["amount"]["cur_zero_rate"] == 1.0
    assert summary["days_to_due"]["status"] == "OK"
