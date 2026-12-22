"""Backup restore verification and RPO calculation helpers for ReconFlow (Module 29)."""
from __future__ import annotations

from datetime import datetime

RECONFLOW_TABLES = (
    "users",
    "vendors",
    "invoices",
    "payments",
    "reconciliation_runs",
    "reconciliation_matches",
    "exceptions",
    "quarantine_records",
    "audit_logs",
)


def rpo_minutes(backups: list[datetime], incident: datetime) -> float:
    """Minutes of potential data loss between the latest pre-incident backup and incident time."""
    before = [b for b in backups if b <= incident]
    if not before:
        raise ValueError("no backup before the incident")
    return round((incident - max(before)).total_seconds() / 60, 1)


def compare_table_snapshots(
    source: dict[str, tuple[int, str]],
    restored: dict[str, tuple[int, str]],
) -> list[str]:
    """Compare {table: (row_count, checksum)} maps; returns an empty list when identical."""
    problems: list[str] = []
    for table in sorted(source):
        if table not in restored:
            problems.append(f"{table}: missing")
        elif source[table][0] != restored[table][0]:
            problems.append(f"{table}: {source[table][0]} rows, restored {restored[table][0]}")
        elif source[table][1] != restored[table][1]:
            problems.append(f"{table}: rows differ")
    for table in sorted(restored):
        if table not in source:
            problems.append(f"{table}: not in the source")
    return problems
