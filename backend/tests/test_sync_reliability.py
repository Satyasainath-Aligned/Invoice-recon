"""Reliability tests for the real-data sync: retries, incremental paging, backoff, startup run, status."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.services import nyc_open_data
from app.services.nyc_open_data import NOTES_PREFIX, _get_with_retry, fetch_nyc_omo_since
from app.services.sync_scheduler import RealDataSyncService


# --- retry/backoff helper ---------------------------------------------------------------------


class _FakeClient:
    """Returns queued responses/exceptions from `.get` in order."""

    def __init__(self, outcomes: list[Any]):
        self.outcomes = list(outcomes)
        self.calls = 0

    def get(self, url: str, params: dict[str, Any]) -> httpx.Response:
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return httpx.Response(outcome, json=[])


def test_get_with_retry_recovers_from_5xx_and_transport_errors():
    sleeps: list[float] = []
    client = _FakeClient([503, httpx.ConnectTimeout("slow"), 200])
    resp = _get_with_retry(client, "http://x", {}, retries=3, backoff=1.0, sleep=sleeps.append)  # type: ignore[arg-type]
    assert resp.status_code == 200
    assert client.calls == 3
    # Exponential backoff: ~1s then ~2s (plus <0.25s jitter).
    assert len(sleeps) == 2
    assert 1.0 <= sleeps[0] < 1.3 and 2.0 <= sleeps[1] < 2.3


def test_get_with_retry_does_not_retry_client_errors_and_gives_up_after_limit():
    client = _FakeClient([404])
    assert _get_with_retry(client, "http://x", {}, sleep=lambda _s: None).status_code == 404  # type: ignore[arg-type]
    assert client.calls == 1

    failing = _FakeClient([httpx.ConnectError("down")] * 3)
    with pytest.raises(httpx.ConnectError):
        _get_with_retry(failing, "http://x", {}, retries=2, sleep=lambda _s: None)  # type: ignore[arg-type]
    assert failing.calls == 3  # initial try + 2 retries

    # A persistent 5xx is returned (not raised) after the last retry so the caller can raise_for_status.
    stuck = _FakeClient([500, 500, 500])
    assert _get_with_retry(stuck, "http://x", {}, retries=2, sleep=lambda _s: None).status_code == 500  # type: ignore[arg-type]


# --- incremental, paged fetch -----------------------------------------------------------------


def _raw_row(n: int) -> dict[str, Any]:
    return {
        "paymentid": f"{100000 + n}",
        "invoicebillamount": "100.00",
        "invoicepayamount": "100.00",
        "invoicedate": "2026-12-10T00:00:00.000",
        "datetransferdof": "2026-12-11T00:00:00.000",
        "omonumber": "ER1",
        "unique_key": str(n),
    }


def test_fetch_since_pages_until_short_page_and_applies_overlap(monkeypatch: pytest.MonkeyPatch):
    pages = {0: [_raw_row(n) for n in range(3)], 3: [_raw_row(n) for n in range(3, 5)]}
    seen: list[dict[str, Any]] = []

    def fake_page(client, *, min_date: str, limit: int, offset: int):
        seen.append({"min_date": min_date, "limit": limit, "offset": offset})
        return pages.get(offset, [])

    monkeypatch.setattr(nyc_open_data, "_fetch_raw_page", fake_page)
    monkeypatch.setattr(nyc_open_data, "_fetch_omo_metadata", lambda client, omos: {})

    invoices, payments = fetch_nyc_omo_since("2026-12-10", limit=100, page_size=3, overlap_days=7)

    assert [s["offset"] for s in seen] == [0, 3]  # second page was short (2 < 3) -> stop, no third call
    assert all(s["min_date"] == "2026-12-03" for s in seen)  # watermark minus 7 days
    assert len(invoices) == 5 and len(payments) == 5


def test_fetch_since_respects_limit_dedupes_and_uses_default_without_watermark(monkeypatch: pytest.MonkeyPatch):
    seen: list[dict[str, Any]] = []

    def fake_page(client, *, min_date: str, limit: int, offset: int):
        seen.append({"min_date": min_date, "limit": limit, "offset": offset})
        # Pages overlap by one row (data shifted mid-paging): row ids repeat across pages.
        start = max(0, offset - 1)
        return [_raw_row(n) for n in range(start, start + limit)]

    monkeypatch.setattr(nyc_open_data, "_fetch_raw_page", fake_page)
    monkeypatch.setattr(nyc_open_data, "_fetch_omo_metadata", lambda client, omos: {})

    invoices, _ = fetch_nyc_omo_since(None, limit=6, page_size=4, default_min_date="2026-01-01")

    assert seen[0]["min_date"] == "2026-01-01"
    assert [s["limit"] for s in seen] == [4, 2]  # never asks for more than the remaining budget
    ids = [r["invoice_id"] for r in invoices]
    assert len(ids) == len(set(ids))  # duplicated rows across pages collapse


# --- service behaviour ------------------------------------------------------------------------


def _fake_incremental(calls: list[dict[str, Any]]):
    def fetch(since, *, limit):
        calls.append({"since": since, "limit": limit})
        return (
            [{"invoice_id": "INV-910001", "vendor": "Plumbing - Brooklyn", "amount": 500.0,
              "due_date": "2026-12-01", "status": "open", "notes": f"{NOTES_PREFIX} test"}],
            [{"payment_id": "P-910001", "invoice_ref": "INV-910001", "payer_name": "Plumbing - Brooklyn",
              "amount_paid": 500.0, "paid_on": "2026-12-01", "source_file": "test"}],
        )

    return fetch


def _service(client: TestClient, **kwargs: Any) -> RealDataSyncService:
    state = client.app.state
    kwargs.setdefault("enabled_sources", ["nyc_hpd"])
    return RealDataSyncService(
        ingestion_service=state.ingestion_service,
        reconciliation_service=state.reconciliation_service,
        audit_repo=state.audit_repo,
        **kwargs,
    )


def test_incremental_run_uses_watermark_and_caps(client: TestClient):
    calls: list[dict[str, Any]] = []
    watermark = {"value": None}
    svc = _service(
        client,
        incremental_fetcher=_fake_incremental(calls),
        watermark_provider=lambda: watermark["value"],
        default_limit=200,
        max_rows=1500,
    )

    first = svc.run_sync()
    assert calls[-1] == {"since": None, "limit": 200}  # nothing stored yet -> bounded first load
    assert first["ok"] and first["status"]["running"] is False  # status reported after the lock is released

    watermark["value"] = "2026-12-01"
    second = svc.run_sync()
    assert calls[-1] == {"since": "2026-12-01", "limit": 1500}  # incremental -> larger per-run budget
    assert second["summary"]["since"] == "2026-12-01"
    assert svc.status()["synced_through"] == "2026-12-01"

    manual = svc.run_sync(limit=50)
    assert calls[-1]["limit"] == 50  # an explicit limit always wins


def test_broken_watermark_lookup_falls_back_to_full_fetch(client: TestClient):
    calls: list[dict[str, Any]] = []

    def boom() -> str | None:
        raise RuntimeError("db hiccup")

    svc = _service(client, incremental_fetcher=_fake_incremental(calls), watermark_provider=boom)
    result = svc.run_sync()
    assert result["ok"] is True
    assert calls[-1]["since"] is None


def test_failures_back_off_then_reset_on_success(client: TestClient):
    outcomes = [RuntimeError("upstream down"), RuntimeError("still down"), "ok"]
    calls: list[dict[str, Any]] = []
    good = _fake_incremental(calls)

    def flaky(since, *, limit):
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return good(since, limit=limit)

    svc = _service(client, incremental_fetcher=flaky, enabled=True, interval_hours=3, retry_base_minutes=15)

    t0 = datetime.now(timezone.utc)
    r1 = svc.run_sync()
    assert r1["ok"] is False and r1["status"]["running"] is False
    assert r1["status"]["consecutive_failures"] == 1
    delay1 = datetime.fromisoformat(r1["status"]["next_run_at"]) - t0
    assert timedelta(minutes=14) < delay1 < timedelta(minutes=16)  # retry in ~15 min, not 3 hours

    r2 = svc.run_sync()
    assert r2["status"]["consecutive_failures"] == 2
    delay2 = datetime.fromisoformat(r2["status"]["next_run_at"]) - t0
    assert timedelta(minutes=29) < delay2 < timedelta(minutes=31)  # doubled

    r3 = svc.run_sync()
    assert r3["ok"] is True and r3["status"]["consecutive_failures"] == 0
    delay3 = datetime.fromisoformat(r3["status"]["next_run_at"]) - t0
    assert timedelta(hours=2, minutes=59) < delay3 < timedelta(hours=3, minutes=1)  # back to the normal interval


def test_backoff_never_exceeds_the_interval(client: TestClient):
    svc = _service(
        client,
        incremental_fetcher=lambda since, *, limit: (_ for _ in ()).throw(RuntimeError("down")),
        enabled=True,
        interval_hours=1,
        retry_base_minutes=45,
    )
    for _ in range(3):
        svc.run_sync()
    delay = datetime.fromisoformat(svc.status()["next_run_at"]) - datetime.now(timezone.utc)
    assert delay <= timedelta(hours=1)


def test_startup_run_is_scheduled_within_seconds_when_enabled(client: TestClient):
    eager = _service(client, enabled=True, interval_hours=3, run_on_start=True)
    lazy = _service(client, enabled=True, interval_hours=3, run_on_start=False)
    try:
        eager.start_scheduler()
        lazy.start_scheduler()
        now = datetime.now(timezone.utc)
        assert datetime.fromisoformat(eager.status()["next_run_at"]) - now < timedelta(seconds=30)
        assert datetime.fromisoformat(lazy.status()["next_run_at"]) - now > timedelta(hours=2, minutes=59)
    finally:
        eager.stop_scheduler()
        lazy.stop_scheduler()


def test_concurrent_run_is_rejected_without_clearing_the_running_flag(client: TestClient):
    svc = _service(client, incremental_fetcher=_fake_incremental([]))
    svc._running = True  # simulate a run in progress
    result = svc.run_sync()
    assert result["started"] is False
    assert svc.status()["running"] is True  # the rejected call must not clear the other run's flag


# --- watermark query --------------------------------------------------------------------------


def test_latest_due_date_only_counts_invoices_from_the_synced_source(client: TestClient):
    repo = client.app.state.invoice_repo
    assert repo.latest_due_date_for_notes_prefix(NOTES_PREFIX) is None

    repo.upsert_many(
        [
            {"invoice_id": "INV-920001", "vendor": "Acme", "amount": 10.0, "due_date": date(2026, 12, 5),
             "notes": f"{NOTES_PREFIX} a"},
            {"invoice_id": "INV-920002", "vendor": "Acme", "amount": 10.0, "due_date": date(2026, 12, 9),
             "notes": f"{NOTES_PREFIX} b"},
            # A manually entered invoice with a later date must not move the watermark.
            {"invoice_id": "INV-920003", "vendor": "Acme", "amount": 10.0, "due_date": date(2027, 3, 1),
             "notes": "typed in by a clerk"},
        ]
    )
    assert repo.latest_due_date_for_notes_prefix(NOTES_PREFIX) == "2026-12-09"
    # LIKE wildcards in the prefix are treated literally.
    assert repo.latest_due_date_for_notes_prefix("%") is None
