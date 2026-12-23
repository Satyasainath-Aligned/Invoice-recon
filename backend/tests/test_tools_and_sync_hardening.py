"""Regression tests for read-only assistant tools and sync hardening."""
from __future__ import annotations

from datetime import date
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.ml_bridge import ensure_ml_on_path

ensure_ml_on_path()
from app.db.schema import exceptions as exceptions_table
from app.services import nyc_open_data, sources
from recon_ml.llm import gateway as gateway_module
from recon_ml.llm.gateway import Gateway
from recon_ml.llm.tools import Toolbox


class _CountingLLM:
    name = "counting"

    def __init__(self):
        self.calls = 0

    def complete(self, system: str, user: str, temperature: float = 0.0, max_tokens: int = 600):
        from recon_ml.llm.client import Reply

        self.calls += 1
        return Reply(f"answer-{self.calls}", self.name, 1, 1)


def test_toolbox_exposes_read_only_live_summaries(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    app = client.app
    invoice_repo = app.state.invoice_repo
    invoice_repo.create(
        {
            "invoice_id": "INV-410",
            "vendor": "Northwind",
            "amount": 120.0,
            "due_date": date.today(),
            "status": "open",
            "origin": "nyc_hpd",
        }
    )
    invoice_repo.create(
        {
            "invoice_id": "INV-411",
            "vendor": "Northwind",
            "amount": 80.0,
            "due_date": date.today(),
            "status": "matched",
            "origin": "nyc_hpd",
        }
    )
    invoice_repo.create(
        {
            "invoice_id": "INV-412",
            "vendor": "Southwind",
            "amount": 400.0,
            "due_date": date.today(),
            "status": "exception",
        }
    )
    northwind = next(row for row in app.state.vendor_repo.list_summaries() if row["name"] == "Northwind")
    app.state.vendor_repo.update_do_not_contact(northwind["vendor_id"], True)
    with app.state.engine.begin() as conn:
        conn.execute(
            exceptions_table.insert(),
            [
                {
                    "category": "value_mismatch",
                    "severity": "high",
                    "status": "open",
                    "invoice_id": "INV-410",
                    "detail": "Amount mismatch",
                },
                {
                    "category": "missing_payment",
                    "severity": "medium",
                    "status": "open",
                    "invoice_id": "INV-412",
                    "detail": "No payment received",
                },
                {
                    "category": "unknown_reference",
                    "severity": "low",
                    "status": "open",
                    "invoice_id": None,
                    "detail": "Unlinked reference",
                },
            ],
        )

    monkeypatch.setattr(
        "recon_ml.llm.tools.model_status",
        lambda: {
            "deployed": False,
            "model": None,
            "target_mode": None,
            "threshold": 0.5,
            "calibrated": False,
            "score_warning": "No model deployed.",
        },
    )
    # The original three-argument constructor remains compatible and finds the vendor repo
    # through InvoiceRepository.
    toolbox = Toolbox(invoice_repo, app.state.recon_repo, app.state.retriever)

    aging = toolbox.run("aging_summary", {})
    assert aging["total_unpaid_count"] == 2
    assert aging["buckets"][1]["count"] == 2

    breakdown = toolbox.run("exception_breakdown", {})
    assert breakdown == {
        "count": 3,
        "by_category": {"missing_payment": 1, "unknown_reference": 1, "value_mismatch": 1},
        "by_severity": {"high": 1, "low": 1, "medium": 1},
        "by_origin": {"nyc_hpd": 1, "unknown": 2},
    }

    vendors = toolbox.run("vendor_summary", {"limit": 2})
    assert vendors["items"][0]["vendor"] == "Southwind"
    northwind_summary = toolbox.run("vendor_summary", {"vendor": "northwind"})
    assert northwind_summary["items"] == [
        {
            "vendor": "Northwind",
            "invoice_count": 2,
            "exposure": 120.0,
            "match_rate_percent": 50.0,
            "do_not_contact": True,
        }
    ]
    assert "bad arguments" in toolbox.run("vendor_summary", {"limit": 0})["error"]
    assert toolbox.run("get_model_status", {})["deployed"] is False


def test_gateway_cache_is_lru_bounded_and_expires(monkeypatch: pytest.MonkeyPatch):
    clock = [100.0]
    monkeypatch.setattr(gateway_module.time, "monotonic", lambda: clock[0])
    llm = _CountingLLM()
    gateway = Gateway(llm, cache_max_entries=2, cache_ttl_seconds=10)

    gateway.complete("system", "Question: first")
    gateway.complete("system", "Question: second")
    gateway.complete("system", "Question: first")  # refresh first's LRU position
    gateway.complete("system", "Question: third")  # evicts second
    assert len(gateway.cache) == 2

    gateway.complete("system", "Question: second")
    assert llm.calls == 4

    clock[0] += 11
    gateway.complete("system", "Question: first")
    assert llm.calls == 5
    assert len(gateway.cache) == 1


def test_gateway_cache_settings_are_read_from_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LLM_CACHE_MAX_ENTRIES", "7")
    monkeypatch.setenv("LLM_CACHE_TTL_SECONDS", "12.5")
    gateway = Gateway(_CountingLLM())
    assert gateway.cache_max_entries == 7
    assert gateway.cache_ttl_seconds == 12.5


@pytest.mark.parametrize("status", ["matched", "exception"])
def test_invoice_resync_preserves_reconciled_status(client: TestClient, status: str):
    repo = client.app.state.invoice_repo
    row = {
        "invoice_id": "INV-420",
        "vendor": "Reconciled Vendor",
        "amount": 100.0,
        "due_date": date(2026, 12, 1),
        "status": status,
    }
    assert repo.upsert_many([row]) == 1

    assert repo.upsert_many([{**row, "amount": 125.0, "status": "open"}]) == 1
    current = repo.get("INV-420")
    assert current["status"] == status
    assert current["amount"] == 125.0


class _QueuedClient:
    def __init__(self, outcomes: list[Any]):
        self.outcomes = list(outcomes)
        self.calls = 0

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, _url: str, params: dict[str, Any]):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return httpx.Response(outcome, json=[], request=httpx.Request("GET", _url))


@pytest.mark.parametrize("source_id", ["nyc_hpd", "montgomery_md", "college_station_tx", "cook_county_il"])
@pytest.mark.parametrize(
    "transient",
    [
        429,
        501,
        "timeout",
    ],
)
def test_source_connectors_retry_transient_http_failures(
    monkeypatch: pytest.MonkeyPatch,
    source_id: str,
    transient: Any,
):
    fetcher_module = sources.registry
    failure = httpx.ReadTimeout("timed out") if transient == "timeout" else transient
    queued_client = _QueuedClient([failure, 200])
    monkeypatch.setattr(fetcher_module.httpx, "Client", lambda **_kwargs: queued_client)

    original_retry = nyc_open_data._get_with_retry

    def retry_without_wait(client, url, params):
        return original_retry(client, url, params, retries=1, backoff=0, sleep=lambda _delay: None)

    monkeypatch.setattr(fetcher_module, "_get_with_retry", retry_without_wait)
    monkeypatch.setattr(nyc_open_data, "_get_with_retry", retry_without_wait)

    invoices, payments = fetcher_module.SOURCE_CONNECTORS[source_id].fetcher(limit=1)
    assert invoices == []
    assert payments == []
    assert queued_client.calls == 2
