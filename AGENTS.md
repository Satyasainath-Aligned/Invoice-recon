# AGENTS.md: Working in ReconFlow (`invoice-reconciliation-app`)

Keep changes minimal, spec-driven, and strictly grounded in live database state.

## Project

ReconFlow is a full-stack Invoice & Payment Reconciliation platform:
- `backend/`: FastAPI, SQLAlchemy Core (SQLite in dev, PostgreSQL in staging/prod), Alembic, JWT RBAC (`viewer < clerk < admin`), JSON logging + OpenTelemetry traces + Prometheus `/metrics`.
- `frontend/`: React 18 + TypeScript + Vite 6 SPA.
- `ml/`: Standalone `recon_ml` package for data reasoning, gated exception-risk ML, PSI drift monitoring, and the M21 agentic assistant (live SQL tools, guardrails, gateway, tracing).

## Commands

- Backend tests: `cd backend && uv run pytest -q` (or `pytest -q` inside the active venv with `PYTHONPATH=src`)
- Backend migrations: `cd backend && alembic upgrade head`
- Backend dev server: `cd backend && uvicorn app.main:app --reload --host 127.0.0.1 --port 8001`
- Frontend build: `cd frontend && npm run build`
- ML reasoning report: `cd ml && python scripts/reasoning_report.py`

## Layout

- `backend/src/app/api/v1/` — versioned HTTP endpoints (no direct SQL)
- `backend/src/app/services/` — business logic and orchestration
- `backend/src/app/repositories/` — SQLAlchemy Core data-access layer
- `backend/src/app/db/` — schema, seeding, and least-privilege PostgreSQL role script (`roles.py`)
- `backend/src/app/core/` — validated config/secrets, DB engine, JWT security, error envelope, observability
- `backend/migrations/versions/` — Alembic expand/contract migrations
- `ml/src/recon_ml/` — ML features/pipeline/gates, PSI `drift.py`, and `llm/` (RAG, tools, agent, guardrails, gateway, tracing)
- `deploy/` — Prometheus alert rules and least-privilege IAM policy
- `docs/` — architecture, API spec, data contracts, cloud mapping, runbooks

## Conventions

- Keep matching, totals, aging buckets, and RBAC deterministic (never delegate them to an LLM).
- Every API error uses `{"error": {"code": ..., "message": ..., "details": ...}}`.
- Keep all schema changes expand/contract (nullable columns first, backwards-compatible `downgrade()`).
- Log and trace assistant inputs **only after** PII redaction (`recon_ml.llm.guardrails.redact_pii`).

## Boundaries

- Never commit `.env`, `secrets/`, `logs/`, or real database dumps.
- Never grant `UPDATE`/`DELETE` on `audit_logs` or DDL rights to the runtime `app_rw` DB role.
- Never edit acceptance/contract tests just to make failing implementation code pass.
- Never deploy an ML model that fails `check_data_readiness()` or `passes_promotion_gate()`.

## Done means

- All relevant backend tests pass (`pytest -q`) and `npm run build` succeeds for frontend changes.
- Config/secrets pass fail-fast validation in `staging`/`prod`.
- New endpoints enforce RBAC and document request/response shapes via Pydantic models.
