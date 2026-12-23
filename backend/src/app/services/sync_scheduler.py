"""Thread-safe multi-source real-data sync service with an optional in-app background scheduler.

Reliability behaviour (merged from PR #1 by D12rocks):
- Incremental NYC sync: fetches everything newer than the newest synced NYC invoice date (minus a
  small overlap window), paged, instead of re-reading only the newest N rows.
- Runs once shortly after startup (when enabled) so data is fresh without waiting a full interval.
- Failures are retried sooner than the normal interval, with exponential backoff.
- Run status is reported after the run lock is released (never "running" in a finished result),
  and rejected concurrent calls never clear a newer run's flag.

Limitation: the run lock is per process. With several API worker processes, each would run its own
scheduler; upserts are idempotent so data stays correct, but reconciliation runs would duplicate.
"""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from app.repositories.audit_repo import AuditRepository
from app.services.ingestion_service import IngestionService
from app.services.nyc_open_data import fetch_nyc_omo_since, to_json_bytes
from app.services.reconciliation_service import ReconciliationService
from app.services.sources import DEFAULT_SOURCE_ID, SOURCE_CONNECTORS, fetch_source_records, list_sources

logger = logging.getLogger("app.sync")

STARTUP_DELAY_SECONDS = 5
POLL_SECONDS = 5.0


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes"}


class RealDataSyncService:
    """Fetches real public invoice/payment feeds, ingests them, and runs reconciliation."""

    def __init__(
        self,
        *,
        ingestion_service: IngestionService,
        reconciliation_service: ReconciliationService,
        audit_repo: AuditRepository,
        fetcher: Callable[..., tuple[list[dict[str, Any]], list[dict[str, Any]]]] | None = None,
        incremental_fetcher: Callable[..., tuple[list[dict[str, Any]], list[dict[str, Any]]]] = fetch_nyc_omo_since,
        watermark_provider: Callable[[], str | None] | None = None,
        enabled: bool | None = None,
        interval_hours: int | None = None,
        default_limit: int | None = None,
        max_rows: int | None = None,
        run_on_start: bool | None = None,
        retry_base_minutes: int = 15,
        enabled_sources: list[str] | None = None,
        tolerance: float = 0.50,
        on_synced: Callable[[], dict[str, Any]] | None = None,
    ):
        # `on_synced` runs after every successful sync (e.g. refresh the assistant's embedding index).
        # Its failure never fails the sync.
        self.on_synced = on_synced
        self.ingestion_service = ingestion_service
        self.reconciliation_service = reconciliation_service
        self.audit_repo = audit_repo
        # A custom `fetcher(limit=...)` (used by tests) bypasses incremental fetching entirely.
        self.fetcher = fetcher
        self.incremental_fetcher = incremental_fetcher
        self.watermark_provider = watermark_provider
        self.enabled = enabled if enabled is not None else _env_bool("AUTO_SYNC_ENABLED", False)
        self.interval_hours = max(
            1,
            interval_hours if interval_hours is not None else int(os.environ.get("AUTO_SYNC_INTERVAL_HOURS", "3")),
        )
        self.default_limit = max(
            1,
            min(
                5000,
                default_limit if default_limit is not None else int(os.environ.get("AUTO_SYNC_LIMIT", "200")),
            ),
        )
        # Cap on rows per incremental NYC run once a watermark exists (first run uses default_limit).
        self.max_rows = max(
            1,
            min(20000, max_rows if max_rows is not None else int(os.environ.get("AUTO_SYNC_MAX_ROWS", "2000"))),
        )
        self.run_on_start = run_on_start if run_on_start is not None else _env_bool("AUTO_SYNC_RUN_ON_START", True)
        self.retry_base_minutes = max(1, retry_base_minutes)

        raw_sources = os.environ.get("AUTO_SYNC_SOURCES", "").strip()
        if enabled_sources is not None:
            self.enabled_sources = [s for s in enabled_sources if s in SOURCE_CONNECTORS] or [DEFAULT_SOURCE_ID]
        elif raw_sources:
            parsed = [s.strip() for s in raw_sources.split(",") if s.strip() in SOURCE_CONNECTORS]
            self.enabled_sources = parsed or [DEFAULT_SOURCE_ID]
        elif fetcher is not None or incremental_fetcher is not fetch_nyc_omo_since:
            # Keep injected-fetcher tests isolated to the default NYC source.
            self.enabled_sources = [DEFAULT_SOURCE_ID]
        else:
            self.enabled_sources = list(SOURCE_CONNECTORS.keys())
        self.tolerance = tolerance

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False
        self._last_run_at: datetime | None = None
        self._last_status: str = "idle"
        self._last_summary: dict[str, Any] | None = None
        self._last_error: str | None = None
        self._next_run_at: datetime | None = None
        self._consecutive_failures = 0
        self._last_since: str | None = None

    def _status_unlocked(self) -> dict[str, Any]:
        return {
            "source": ",".join(self.enabled_sources),
            "enabled": self.enabled,
            "interval_hours": self.interval_hours,
            "default_limit": self.default_limit,
            "enabled_sources": list(self.enabled_sources),
            "available_sources": list_sources(),
            "running": self._running,
            "last_run_at": _iso(self._last_run_at),
            "last_status": self._last_status,
            "last_summary": dict(self._last_summary) if self._last_summary else None,
            "last_error": self._last_error,
            "next_run_at": _iso(self._next_run_at),
            "consecutive_failures": self._consecutive_failures,
            "synced_through": self._last_since,
        }

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status_unlocked()

    def _current_watermark(self) -> str | None:
        """Newest NYC invoice date already stored, or None when nothing is stored."""
        if self.watermark_provider is None:
            return None
        try:
            return self.watermark_provider()
        except Exception:  # a broken watermark lookup must not block the sync; fall back to a full fetch
            logger.warning("Could not read sync watermark; falling back to a non-incremental fetch", exc_info=True)
            return None

    def _failure_delay(self) -> timedelta:
        """Backoff after n consecutive failures: base * 2^(n-1) minutes, never longer than the interval."""
        minutes = self.retry_base_minutes * (2 ** max(0, self._consecutive_failures - 1))
        return min(timedelta(minutes=minutes), timedelta(hours=self.interval_hours))

    def _fetch_for_source(
        self, src_id: str, limit: int | None
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
        if self.fetcher is not None:
            row_limit = max(1, min(5000, limit or self.default_limit))
            inv_rows, pay_rows = self.fetcher(limit=row_limit)
            return inv_rows, pay_rows, None
        if src_id == DEFAULT_SOURCE_ID:
            since = self._current_watermark()
            cap = limit or (self.max_rows if since else self.default_limit)
            inv_rows, pay_rows = self.incremental_fetcher(since, limit=max(1, min(20000, cap)))
            return inv_rows, pay_rows, since
        row_limit = max(1, min(5000, limit or self.default_limit))
        inv_rows, pay_rows = fetch_source_records(src_id, limit=row_limit)
        return inv_rows, pay_rows, None

    def run_sync(
        self,
        *,
        source: str | None = None,
        limit: int | None = None,
        actor_user_id: int | None = None,
        trigger: str = "manual",
    ) -> dict[str, Any]:
        """Run one sync cycle for a single source or `'all'` enabled sources safely."""
        target = (source or "all").strip().lower()
        if target == "all":
            targets = list(self.enabled_sources)
        elif target in SOURCE_CONNECTORS:
            targets = [target]
        else:
            valid = ", ".join(["all", *SOURCE_CONNECTORS.keys()])
            return {
                "started": True,
                "ok": False,
                "error": f"Unknown source {target!r} (valid: {valid})",
                "status": self.status(),
            }

        with self._lock:
            if self._running:
                return {"started": False, "reason": "A sync is already running", "status": self._status_unlocked()}
            self._running = True
            self._last_status = "running"
            self._last_error = None

        started_at = _utc_now()
        since: str | None = None
        released = False
        try:
            total_inv = 0
            total_pay = 0
            total_up_inv = 0
            total_up_pay = 0
            total_quar = 0
            synced_sources: list[str] = []
            errors: list[str] = []

            for src_id in targets:
                try:
                    inv_rows, pay_rows, src_since = self._fetch_for_source(src_id, limit)
                    if src_id == DEFAULT_SOURCE_ID:
                        since = src_since
                    inv_res = self.ingestion_service.ingest_invoices(
                        filename=f"{src_id}_invoices.json",
                        content=to_json_bytes(inv_rows),
                        actor_user_id=actor_user_id,
                    )
                    pay_res = self.ingestion_service.ingest_payments(
                        filename=f"{src_id}_payments.json",
                        content=to_json_bytes(pay_rows),
                        actor_user_id=actor_user_id,
                    )
                    total_inv += len(inv_rows)
                    total_pay += len(pay_rows)
                    total_up_inv += inv_res["upserted_rows"]
                    total_up_pay += pay_res["upserted_rows"]
                    total_quar += inv_res["quarantined_rows"] + pay_res["quarantined_rows"]
                    synced_sources.append(src_id)
                except Exception as src_exc:
                    errors.append(f"{src_id}: {str(src_exc)[:160]}")

            if not synced_sources:
                raise RuntimeError("; ".join(errors) or "No sources synced")

            run = self.reconciliation_service.run_reconciliation(
                actor_user_id=actor_user_id,
                tolerance=self.tolerance,
            )
            summary = {
                "trigger": trigger,
                "sources": synced_sources,
                "fetched_invoices": total_inv,
                "fetched_payments": total_pay,
                "upserted_invoices": total_up_inv,
                "upserted_payments": total_up_pay,
                "quarantined_rows": total_quar,
                "run_id": run["run_id"],
                "matched_count": run["matched_count"],
                "exception_count": run["exception_count"],
                "since": since,
            }
            self.audit_repo.log(
                user_id=actor_user_id,
                action="sync_real_data",
                entity_type="source",
                entity_id=",".join(synced_sources)[:50],
                summary=(
                    f"[{trigger}] Synced {', '.join(synced_sources)}: {total_inv} inv / {total_pay} pay -> "
                    f"Run #{run['run_id']}: {run['matched_count']} matched, {run['exception_count']} exceptions"
                ),
            )
            if self.on_synced is not None:
                try:
                    index_result = self.on_synced()
                    summary["index"] = {
                        k: index_result.get(k) for k in ("documents", "embedded", "removed", "embedder", "seconds")
                    }
                except Exception as index_exc:
                    logger.warning("Post-sync hook failed: %s", str(index_exc)[:200])
                    summary["index"] = {"error": str(index_exc)[:160]}
            err_msg = "; ".join(errors) if errors else None
            with self._lock:
                self._last_run_at = started_at
                self._last_status = "ok"
                self._last_summary = summary
                self._last_error = err_msg
                if since is not None:
                    self._last_since = since
                self._consecutive_failures = 0
                self._running = False
                released = True
                if self.enabled:
                    self._next_run_at = _utc_now() + timedelta(hours=self.interval_hours)
                status = self._status_unlocked()
            logger.info("Real-data sync completed", extra={"trigger": trigger, **summary})
            return {"started": True, "ok": True, "summary": summary, "status": status}
        except Exception as exc:
            err_msg = str(exc)[:300]
            with self._lock:
                self._last_run_at = started_at
                self._last_status = "error"
                self._last_error = err_msg
                self._consecutive_failures += 1
                self._running = False
                released = True
                if self.enabled:
                    self._next_run_at = _utc_now() + self._failure_delay()
                status = self._status_unlocked()
            logger.warning("Real-data sync failed (attempt %s in a row): %s", status["consecutive_failures"], err_msg)
            return {"started": True, "ok": False, "error": err_msg, "status": status}
        finally:
            # Safety net only: success/error paths above already cleared the flag under the lock. Do not
            # touch it if a newer run has started since (that run owns the flag now).
            if not released:
                with self._lock:
                    self._running = False

    def start_scheduler(self) -> None:
        if not self.enabled or (self._thread and self._thread.is_alive()):
            return
        self._stop_event.clear()
        first_delay = timedelta(seconds=STARTUP_DELAY_SECONDS) if self.run_on_start else timedelta(hours=self.interval_hours)
        with self._lock:
            self._next_run_at = _utc_now() + first_delay
        self._thread = threading.Thread(target=self._loop, name="reconflow-sync", daemon=True)
        self._thread.start()
        logger.info(
            "Auto-sync scheduler started (every %sh, first run %s, limit %s, sources %s)",
            self.interval_hours,
            "at startup" if self.run_on_start else "after one interval",
            self.default_limit,
            ",".join(self.enabled_sources),
        )

    def stop_scheduler(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                with self._lock:
                    next_at = self._next_run_at
                if next_at is not None and _utc_now() >= next_at:
                    self.run_sync(source="all", trigger="scheduled")
            except Exception:  # keep the scheduler thread alive whatever happens in one tick
                logger.exception("Sync scheduler tick failed")
            self._stop_event.wait(timeout=POLL_SECONDS)
