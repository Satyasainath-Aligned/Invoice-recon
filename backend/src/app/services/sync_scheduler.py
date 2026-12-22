"""Thread-safe real-data sync service with an optional in-app background scheduler.

Reliability behaviour:
- Incremental: each run fetches everything newer than the newest synced invoice date (minus a
  small overlap window), paged, instead of re-reading only the newest N rows.
- Runs once shortly after startup (when enabled) so data is fresh without waiting a full interval.
- Failures are retried sooner than the normal interval, with exponential backoff.
- Run status is reported after the run lock is released (never "running" in a finished result).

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
from app.services.nyc_open_data import SOURCE_TAG, fetch_nyc_omo_since, to_json_bytes
from app.services.reconciliation_service import ReconciliationService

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
    """Fetches real NYC Open Data invoices/payments, ingests them, and runs reconciliation."""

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
        tolerance: float = 0.50,
    ):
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
        # Cap on rows per incremental run once a watermark exists (the first run uses default_limit).
        self.max_rows = max(
            1,
            min(20000, max_rows if max_rows is not None else int(os.environ.get("AUTO_SYNC_MAX_ROWS", "2000"))),
        )
        self.run_on_start = run_on_start if run_on_start is not None else _env_bool("AUTO_SYNC_RUN_ON_START", True)
        self.retry_base_minutes = max(1, retry_base_minutes)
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

    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._status_unlocked()

    def _status_unlocked(self) -> dict[str, Any]:
        return {
            "source": SOURCE_TAG,
            "enabled": self.enabled,
            "interval_hours": self.interval_hours,
            "default_limit": self.default_limit,
            "running": self._running,
            "last_run_at": _iso(self._last_run_at),
            "last_status": self._last_status,
            "last_summary": dict(self._last_summary) if self._last_summary else None,
            "last_error": self._last_error,
            "next_run_at": _iso(self._next_run_at),
            "consecutive_failures": self._consecutive_failures,
            "synced_through": self._last_since,
        }

    def _current_watermark(self) -> str | None:
        """Newest invoice date already stored from this source, or None when nothing is stored."""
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

    def run_sync(
        self,
        *,
        limit: int | None = None,
        actor_user_id: int | None = None,
        trigger: str = "manual",
    ) -> dict[str, Any]:
        """Run one sync cycle safely. Never overlaps concurrent manual or scheduled runs."""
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
            if self.fetcher is not None:
                row_limit = max(1, min(5000, limit or self.default_limit))
                inv_rows, pay_rows = self.fetcher(limit=row_limit)
            else:
                since = self._current_watermark()
                cap = limit or (self.max_rows if since else self.default_limit)
                inv_rows, pay_rows = self.incremental_fetcher(since, limit=max(1, min(20000, cap)))

            inv_res = self.ingestion_service.ingest_invoices(
                filename="nyc_open_data_invoices.json",
                content=to_json_bytes(inv_rows),
                actor_user_id=actor_user_id,
            )
            pay_res = self.ingestion_service.ingest_payments(
                filename="nyc_open_data_payments.json",
                content=to_json_bytes(pay_rows),
                actor_user_id=actor_user_id,
            )
            run = self.reconciliation_service.run_reconciliation(
                actor_user_id=actor_user_id,
                tolerance=self.tolerance,
            )
            summary = {
                "trigger": trigger,
                "fetched_invoices": len(inv_rows),
                "fetched_payments": len(pay_rows),
                "upserted_invoices": inv_res["upserted_rows"],
                "upserted_payments": pay_res["upserted_rows"],
                "quarantined_rows": inv_res["quarantined_rows"] + pay_res["quarantined_rows"],
                "run_id": run["run_id"],
                "matched_count": run["matched_count"],
                "exception_count": run["exception_count"],
                "since": since,
            }
            self.audit_repo.log(
                user_id=actor_user_id,
                action="sync_real_data",
                entity_type="source",
                entity_id=SOURCE_TAG,
                summary=(
                    f"[{trigger}] Synced {len(inv_rows)} invoices / {len(pay_rows)} payments -> "
                    f"Run #{run['run_id']}: {run['matched_count']} matched, {run['exception_count']} exceptions"
                ),
            )
            with self._lock:
                self._last_run_at = started_at
                self._last_status = "ok"
                self._last_summary = summary
                self._last_error = None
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
            "Auto-sync scheduler started (every %sh, first run %s, limit %s)",
            self.interval_hours,
            "at startup" if self.run_on_start else "after one interval",
            self.default_limit,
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
                    self.run_sync(trigger="scheduled")
            except Exception:  # keep the scheduler thread alive whatever happens in one tick
                logger.exception("Sync scheduler tick failed")
            self._stop_event.wait(timeout=POLL_SECONDS)
