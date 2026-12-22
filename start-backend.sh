#!/usr/bin/env bash
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")" && pwd)"
if [ ! -f "$REPO_ROOT/.env" ]; then
  cp "$REPO_ROOT/.env.example" "$REPO_ROOT/.env"
  JWT="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  sed -i.bak "s/^JWT_SECRET=.*/JWT_SECRET=$JWT/" "$REPO_ROOT/.env" && rm -f "$REPO_ROOT/.env.bak"
  echo "[ReconFlow] Created .env with a generated JWT_SECRET."
fi
cd "$REPO_ROOT/backend"
uv sync --group dev
uv run alembic upgrade head
uv run python -m app.db.seed
exec uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
