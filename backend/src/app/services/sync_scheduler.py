"""Thread-safe real-data sync service with optional in-app daily background scheduler."""
from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from app.repositories.audit_repo import AuditRepository
from app.services.ingestion_service import IngestionService
from app.services.nyc_open_data import SOURCE_TAG, fetch_nyc_omo_records, to_json_bytes
from app.services.reconciliation_service import ReconciliationService

logger = logging.getLogger("app.sync")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


class RealDataSyncService:
    """Fetches real NYC Open Data invoices/payments, ingests them, and runs reconciliation."""

    def __init__(
        self,
        *,
        ingestion_service: IngestionService,
        reconciliation_service: ReconciliationService,
        audit_repo: AuditRepository,
        fetcher: Callable[..., tuple[list[dict[str, Any]], list[dict[str, Any]]]] = fetch_nyc_omo_records,
        enabled: bool | None = None,
        interval_hours: int | None = None,
        default_limit: int | None = None,
        tolerance: float = 0.50,
    ):
        self.ingestion_service = ingestion_service
        self.reconciliation_service = reconciliation_service
        self.audit_repo = audit_repo
        self.fetcher = fetcher
        self.enabled = (
            enabled
            if enabled is not None
            else os.environ.get("AUTO_SYNC_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
        )
        self.interval_hours = max(
            1,
            interval_hours if interval_hours is not None else int(os.environ.get("AUTO_SYNC_INTERVAL_HOURS", "24")),
        )
        self.default_limit = max(
            1,
            min(
                5000,
                default_limit if default_limit is not None else int(os.environ.get("AUTO_SYNC_LIMIT", "200")),
            ),
        )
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

    def status(self) -> dict[str, Any]:
        with self._lock:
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
            }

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

        row_limit = max(1, min(5000, limit or self.default_limit))
        started_at = _utc_now()
        try:
            inv_rows, pay_rows = self.fetcher(limit=row_limit)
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
                if self.enabled:
                    self._next_run_at = _utc_now() + timedelta(hours=self.interval_hours)
            logger.info("Real-data sync completed", extra={"trigger": trigger, **summary})
            return {"started": True, "ok": True, "summary": summary, "status": self.status()}
        except Exception as exc:
            err_msg = str(exc)[:300]
            with self._lock:
                self._last_run_at = started_at
                self._last_status = "error"
                self._last_error = err_msg
                if self.enabled:
                    self._next_run_at = _utc_now() + timedelta(hours=self.interval_hours)
            logger.warning("Real-data sync failed: %s", err_msg)
            return {"started": True, "ok": False, "error": err_msg, "status": self.status()}
        finally:
            with self._lock:
                self._running = False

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
        }

    def start_scheduler(self) -> None:
        if not self.enabled or (self._thread and self._thread.is_alive()):
            return
        self._stop_event.clear()
        with self._lock:
            self._next_run_at = _utc_now() + timedelta(hours=self.interval_hours)
        self._thread = threading.Thread(target=self._loop, name="reconflow-daily-sync", daemon=True)
        self._thread.start()
        logger.info("Auto-sync scheduler started (every %sh, limit %s)", self.interval_hours, self.default_limit)

    def stop_scheduler(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                next_at = self._next_run_at
            if next_at is not None and _utc_now() >= next_at:
                self.run_sync(trigger="scheduled")
            self._stop_event.wait(timeout=60.0)
