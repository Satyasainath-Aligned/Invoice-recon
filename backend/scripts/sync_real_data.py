"""CLI sync script: fetch real NYC Open Data invoices/payments into ReconFlow & reconcile.

Examples (run from backend/):
    # Start fresh (removes fake sample records, keeps users & chat history) and load 500 real rows:
    uv run python scripts/sync_real_data.py --reset --limit 500

    # Incremental daily sync (safe/idempotent, suitable for Windows Task Scheduler or cron):
    uv run python scripts/sync_real_data.py --limit 200
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import delete

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT / "src"))

from app.core.database import get_engine  # noqa: E402
from app.db.schema import (  # noqa: E402
    audit_logs,
    exceptions,
    invoices,
    payments,
    quarantine_records,
    reconciliation_matches,
    reconciliation_runs,
    vendors,
)
from app.main import create_app  # noqa: E402
from app.services.nyc_open_data import SOURCE_TAG, fetch_nyc_omo_records, to_json_bytes  # noqa: E402


def reset_transactional_data(engine) -> None:
    """Clear transactional/sample rows while keeping user accounts and assistant chat history."""
    with engine.begin() as conn:
        for table in (
            reconciliation_matches,
            exceptions,
            reconciliation_runs,
            quarantine_records,
            payments,
            invoices,
            vendors,
            audit_logs,
        ):
            conn.execute(delete(table))


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync real NYC Open Data OMO invoices into ReconFlow.")
    parser.add_argument("--limit", type=int, default=500, help="Number of latest real rows to fetch (max 5000).")
    parser.add_argument("--offset", type=int, default=0, help="Socrata pagination offset.")
    parser.add_argument("--min-date", type=str, default="2026-01-01", help="Minimum invoice date (YYYY-MM-DD).")
    parser.add_argument("--tolerance", type=float, default=0.50, help="Reconciliation amount tolerance.")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing invoices, payments, vendors, matches, exceptions, and runs first (keeps users).",
    )
    parser.add_argument("--skip-reconcile", action="store_true", help="Only ingest rows without running matching.")
    args = parser.parse_args()

    engine = get_engine()
    app = create_app(engine)

    print(f"Fetching up to {args.limit} real records from {SOURCE_TAG} (since {args.min_date})...")
    inv_rows, pay_rows = fetch_nyc_omo_records(limit=args.limit, min_date=args.min_date, offset=args.offset)
    print(f"Fetched {len(inv_rows)} invoices and {len(pay_rows)} payments.")

    if not inv_rows:
        print("No records fetched — aborting without modifying database.")
        return 1

    if args.reset:
        reset_transactional_data(engine)
        print("Cleared previous transactional/sample data (kept users & chat history).")

    admin = app.state.user_repo.get_by_username("admin")
    actor_id = int(admin["user_id"]) if admin else None

    inv_res = app.state.ingestion_service.ingest_invoices(
        filename="nyc_open_data_invoices.json",
        content=to_json_bytes(inv_rows),
        actor_user_id=actor_id,
    )
    pay_res = app.state.ingestion_service.ingest_payments(
        filename="nyc_open_data_payments.json",
        content=to_json_bytes(pay_rows),
        actor_user_id=actor_id,
    )
    print(
        f"Ingested invoices: {inv_res['upserted_rows']} upserted, {inv_res['quarantined_rows']} quarantined"
    )
    print(
        f"Ingested payments: {pay_res['upserted_rows']} upserted, {pay_res['quarantined_rows']} quarantined"
    )

    if not args.skip_reconcile:
        run = app.state.reconciliation_service.run_reconciliation(actor_user_id=actor_id, tolerance=args.tolerance)
        print(
            f"Reconciliation run #{run['run_id']}: {run['matched_count']} matched, "
            f"{run['exception_count']} active exceptions."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
