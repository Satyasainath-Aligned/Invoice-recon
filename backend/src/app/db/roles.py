"""Provision ReconFlow's least-privilege PostgreSQL runtime login (Module 27).

Run from the migration job (connected as the schema owner) after `alembic upgrade head`:
    python -m app.db.roles

Note on table grants:
- `audit_logs` is strictly append-only (`SELECT, INSERT` only — no `UPDATE` or `DELETE`).
- `reconciliation_matches` allows `DELETE` so automated re-runs can refresh non-manual matches.
- No table allows `DROP`, `ALTER`, or `TRUNCATE` by the API runtime role.
"""
from __future__ import annotations

import os
import re
import sys

from sqlalchemy import text

from app.core.config import SettingsError, read_secret
from app.core.database import get_engine

GRANTS: list[str] = [
    "GRANT CONNECT ON DATABASE {db} TO {user}",
    "GRANT USAGE ON SCHEMA public TO {user}",
    (
        "GRANT SELECT, INSERT, UPDATE ON TABLE "
        "users, vendors, invoices, payments, reconciliation_runs, exceptions, quarantine_records TO {user}"
    ),
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE reconciliation_matches TO {user}",
    "GRANT SELECT, INSERT, DELETE ON TABLE assistant_messages TO {user}",
    # Agent drafts are never deleted: approved/rejected rows are the human-review history.
    "GRANT SELECT, INSERT, UPDATE ON TABLE agent_proposals TO {user}",
    # Derived embedding corpus: rebuilt from the ledger, so stale rows are deleted on re-index.
    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE rag_documents TO {user}",
    "GRANT SELECT, INSERT ON TABLE audit_logs TO {user}",
    "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {user}",
]


def main() -> int:
    user = os.environ.get("APP_DB_USER", "app_rw")
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,30}", user):
        print(f"APP_DB_USER {user!r} is not a valid lowercase SQL identifier")
        return 1
    try:
        password = read_secret("APP_DB_PASSWORD")
    except SettingsError as err:
        print(err)
        return 1
    if not password:
        print("APP_DB_PASSWORD (or APP_DB_PASSWORD_FILE) is not set")
        return 1

    engine = get_engine()
    if engine.dialect.name != "postgresql":
        print("app.db.roles requires PostgreSQL")
        return 1

    escaped = "'" + password.replace("'", "''") + "'"
    with engine.begin() as conn:
        db = conn.execute(text("SELECT current_database()")).scalar()
        exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :u"), {"u": user}).scalar()
        conn.execute(text(f'{"ALTER" if exists else "CREATE"} ROLE "{user}" LOGIN PASSWORD {escaped}'))
        for grant in GRANTS:
            conn.execute(text(grant.format(db=f'"{db}"', user=f'"{user}"')))
    print(f"Configured least-privilege role {user}: {len(GRANTS)} grants applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
