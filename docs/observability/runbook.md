# Runbook: ReconFlow API (`invoice-reconciliation-app`)

Every alert in `deploy/observability/alerts.yml` maps to a section below.

## high-error-rate

- Symptoms: More than 5% of API requests return HTTP 5xx over 5 minutes (`HighErrorRate` page alert).
- First checks: Filter structured JSON logs for `status >= 500` and `exc` by `request_id`/`trace_id`, check `/ready` and `/health`, and inspect the most recent deploy SHA.
- Fixes: Roll back to the previous ECS task definition/image tag if errors began right after a release. If logs show `InsufficientPrivilege`, re-run `python -m app.db.roles` from the migration task. If DB is unreachable, restore RDS/container connectivity.
- Escalate: Page the backend on-call engineer if error rate stays above 1% for 10 minutes after rollback.

## slow-requests

- Symptoms: p95 request duration exceeds 0.5 seconds for 10 minutes (`SlowRequests` ticket alert).
- First checks: Query `/metrics` for `http_request_duration_seconds` by `route` template, check slow `duration_ms` entries in JSON logs, and review database CPU/connections/locks.
- Fixes: Roll back if latency regressed after a release; otherwise investigate missing indexes or oversized unpaginated queries.
- Escalate: Notify the backend/DB lead if p95 remains above 0.5s after rollback.

## rollback-release

- Symptoms: Smoke tests (`/health`, login, `GET /api/v1/invoices?limit=1`) or canary traffic fail after deploying a new image.
- First checks: Inspect active image tag and target group weights in the load balancer / ECS console, and verify `X-Request-ID` logs on the new revision.
- Fixes: Shift 100% traffic back to the last healthy revision, confirm `200` on `/health` and `/api/v1/dashboard/summary`, and leave the failing revision stopped until root cause is fixed.
- Escalate: Notify the release manager if a non-expand schema migration prevents rollback.

## restore-data

- Symptoms: Missing/corrupted rows detected in `invoices`, `payments`, `reconciliation_matches`, `exceptions`, or `audit_logs`.
- First checks: Identify the latest clean RDS snapshot / `pg_dump` before the incident timestamp, confirm RPO impact with `app.core.recovery.rpo_minutes()`, and restore into a **separate** target DB.
- Fixes: Compare every table in `app.core.recovery.RECONFLOW_TABLES` using `compare_table_snapshots()`, smoke-test the API against the restored DB, then cut over traffic.
- Escalate: Page the database owner and finance/ops lead immediately before any destructive cutover, and capture a blameless postmortem.
