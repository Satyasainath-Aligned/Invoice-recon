"""CLI sync script: fetch real public invoices/payments into ReconFlow & reconcile.

Examples (run from backend/):
    # Sync all 4 verified sources (fresh start removes old sample rows, keeps users & chat history):
    uv run python scripts/sync_real_data.py --source all --limit 150 --reset

    # Sync one specific source:
    uv run python scripts/sync_real_data.py --source montgomery_md --limit 200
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
from app.services.nyc_open_data import to_json_bytes  # noqa: E402
from app.services.sources import SOURCE_CONNECTORS, fetch_source_records  # noqa: E402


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
    valid_choices = ["all", *SOURCE_CONNECTORS.keys()]
    parser = argparse.ArgumentParser(description="Sync real public invoice/payment feeds into ReconFlow.")
    parser.add_argument("--source", choices=valid_choices, default="nyc_hpd", help="Source ID or 'all'.")
    parser.add_argument("--limit", type=int, default=200, help="Max rows to fetch per source (max 5000).")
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

    targets = list(SOURCE_CONNECTORS.keys()) if args.source == "all" else [args.source]
    if args.reset:
        reset_transactional_data(engine)
        print("Cleared previous transactional data (kept users & chat history).")

    admin = app.state.user_repo.get_by_username("admin")
    actor_id = int(admin["user_id"]) if admin else None

    for src_id in targets:
        print(f"Fetching up to {args.limit} records from {src_id} (since {args.min_date})...")
        inv_rows, pay_rows = fetch_source_records(
            src_id, limit=args.limit, min_date=args.min_date, offset=args.offset
        )
        inv_res = app.state.ingestion_service.ingest_invoices(
            filename=f"{src_id}_invoices.json",
            content=to_json_bytes(inv_rows),
            actor_user_id=actor_id,
        )
        pay_res = app.state.ingestion_service.ingest_payments(
            filename=f"{src_id}_payments.json",
            content=to_json_bytes(pay_rows),
            actor_user_id=actor_id,
        )
        print(
            f"  [{src_id}] invoices: {inv_res['upserted_rows']} upserted ({inv_res['quarantined_rows']} quar) | "
            f"payments: {pay_res['upserted_rows']} upserted ({pay_res['quarantined_rows']} quar)"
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
