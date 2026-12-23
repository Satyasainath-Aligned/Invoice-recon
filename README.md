# ReconFlow — Invoice & Payment Reconciliation Platform

**ReconFlow** is a full-stack Accounts Payable (AP) and financial reconciliation platform. It replaces manual spreadsheet checking by matching issued invoices against bank payments, flagging discrepancies, isolating bad records into a quarantine queue, syncing **real live government invoice data daily**, and adding an **advisory ML risk pipeline**, a **structured AI Assistant**, and a read-only **MCP Server**.

---

## Table of Contents
1. [Quick Start (2 Commands)](#quick-start-2-commands)
2. [What This Project Is About](#what-this-project-is-about)
3. [Real Users & Role Permissions (`viewer`, `clerk`, `admin`)](#real-users--role-permissions-viewer-clerk-admin)
4. [How Real Data Is Fetched & Synced Every Day](#how-real-data-is-fetched--synced-every-day)
5. [How to Use the App (Page-by-Page Guide)](#how-to-use-the-app-page-by-page-guide)
6. [AI Assistant (`Ask AI`) & Optional Live LLM Setup](#ai-assistant-ask-ai--optional-live-llm-setup)
7. [MCP Server (`backend/mcp_server.py`)](#mcp-server-backendmcp_serverpy)
8. [Machine Learning (`ml/`): Why It Exists & How to Run It](#machine-learning-ml-why-it-exists--how-to-run-it)
9. [API Highlights](#api-highlights)
10. [Testing, Build & Production Notes](#testing-build--production-notes)
11. [Repository Structure & Documentation](#repository-structure--documentation)

---

## Quick Start (2 Commands)

Open **two terminals** inside `invoice-reconciliation-app/`:

### Windows (PowerShell)
- **Terminal 1 — Backend** *(auto-creates `.env` with a random `JWT_SECRET`, syncs Python packages, runs migrations, seeds default accounts, starts FastAPI on `:8001`)*:
  ```powershell
  .\start-backend.ps1
  ```
- **Terminal 2 — Frontend** *(installs `node_modules` if missing, starts Vite UI on `:5180`)*:
  ```powershell
  .\start-frontend.ps1
  ```

### macOS / Linux
- **Terminal 1:** `./start-backend.sh`
- **Terminal 2:** `./start-frontend.sh`

### Open the App
- **Web UI:** `http://127.0.0.1:5180`
- **API Docs (Swagger):** `http://127.0.0.1:8001/docs`
- **Health / Metrics:** `http://127.0.0.1:8001/health` · `http://127.0.0.1:8001/metrics`

> **Accounts:** Local accounts (`admin`, `clerk`, `viewer`) are created by `backend/src/app/db/seed.py`. No hardcoded passwords are stored in this README or shown in the login UI. Set custom passwords in `.env` with `SEED_ADMIN_PASSWORD`, `SEED_CLERK_PASSWORD`, and `SEED_VIEWER_PASSWORD`, or self-register at `/register` (new sign-ups start as read-only `viewer`).

---

## What This Project Is About

In real finance and AP teams, invoices live in one place (ERP / billing) and actual payments arrive in another (bank statements). Staff spend hours checking: *"Was INV-1042 paid? Was it short-paid? Was it paid twice? Which rows have bad dates or missing vendors?"*

**ReconFlow automates that entire lifecycle:**

```text
  Real Live Feed (NYC Open Data, daily)   OR   Manual CSV / JSON Upload
                         │
                         ▼
         1. Clean & Normalize (dates, currency, trimming, dedupe)
                         │
                         ▼
         2. Validate Data Contracts ──(invalid rows)──► Quarantine Queue
                         │                               (fix & reprocess)
                         ▼
         3. 6-Rule Reconciliation Engine (deterministic + fuzzy, idempotent)
            ├─ Matched pairs (exact, normalised, manual)
            └─ Exceptions (missing, orphan, mismatch, duplicate, name mismatch)
                         │
                         ▼
         4. Triage, Aging Buckets, Vendor DNC Controls & Audit Log
                         │
                         ├──► Advisory ML Risk Pipeline (early warning only)
                         ├──► AI Assistant Drawer (SQL tools + RAG + PII redaction)
                         └──► Read-Only MCP Server (for external AI clients)
```

**Core design rule:** Reconciliation matching, counts, aging calculations, and permissions are **100% deterministic**. ML and LLMs only *assist* (risk ranking, explanations, and Q&A) — they never replace financial matching rules.

---

## Real Users & Role Permissions (`viewer`, `clerk`, `admin`)

ReconFlow enforces Role-Based Access Control (**RBAC**) on **both** the UI (restricted buttons are hidden) and the backend API (unauthorized writes return `403 Forbidden`).

> **Note:** *Vendors* are the external companies/contractors you track on the `/vendors` page — they do **not** have logins.

| Role | Real-World User | Can View | Can Modify / Trigger |
| --- | --- | --- | --- |
| **`viewer`** | Auditor, Finance Lead, Stakeholder | Dashboard, Invoices, Bank Payments, Reconciliation, Exceptions, Quarantine, Vendors, Live Data Feed status, **Ask AI** (own chat history) | **Nothing** (strictly read-only). Self-registered users start here. |
| **`clerk`** | AP Specialist, Reconciliation Analyst | Everything `viewer` can view | Create/edit invoices & payments, **Upload CSV/JSON**, **Sync NYC Data**, **Run Reconciliation**, **Manual Match**, resolve/dismiss exceptions, reprocess/discard quarantine, toggle vendor **Do Not Contact**. |
| **`admin`** | Finance Ops Admin, System Owner | Everything `clerk` can view **plus** **Audit Log** & user directory | Everything `clerk` can do **plus** change user roles (`viewer` / `clerk` / `admin`) and activate/deactivate accounts. |

**Easy way to remember:**
- **`viewer`** = Look & ask questions
- **`clerk`** = Do the daily finance work
- **`admin`** = Manage people & audit compliance

---

## How Real Data Is Fetched & Synced Every Day

Instead of relying only on fake sample rows, ReconFlow connects directly to **4 real, free, zero-key public government APIs** actively updated in 2026 via a pluggable connector registry (`backend/src/app/services/sources/`):

| Source ID | Dataset | What It Brings |
| --- | --- | --- |
| **`nyc_hpd`** | `data.cityofnewyork.us` · `emrz-5p35` + `mdbu-nrqn` | Daily contractor invoices & payments with genuine **short-pay mismatches** and work-type/borough labels |
| **`montgomery_md`** | `data.montgomerycountymd.gov` · `vpf9-6irq` | County AP spending with invoice IDs, **PO numbers**, departments, payment statuses & real **unpaid/missing-payment** invoices |
| **`college_station_tx`** | `data.cstx.gov` · `y2v6-fvti` | Municipal open checkbook with invoice numbers, checks, vendors & expense categories |
| **`cook_county_il`** | `datacatalog.cookcountyil.gov` · `4h27-5s9x` | County check register including corporate vendors & multi-invoice batch check references |

### 3 Ways Data Enters ReconFlow

| Method | How it works | When to use |
| --- | --- | --- |
| **1. Automatic Sync (built-in)** | FastAPI `lifespan` runs a background daemon thread (`RealDataSyncService`) controlled by `.env`: `AUTO_SYNC_ENABLED=true`, `AUTO_SYNC_INTERVAL_HOURS=3`, `AUTO_SYNC_LIMIT=200` (first run), `AUTO_SYNC_MAX_ROWS=2000` (incremental NYC cap), `AUTO_SYNC_RUN_ON_START=true`, `AUTO_SYNC_SOURCES=nyc_hpd,montgomery_md,college_station_tx,cook_county_il`. | Runs once shortly after startup, then every 3h while the backend is running. NYC fetches incrementally (7-day overlap, paged) with retry/backoff and failure backoff. Shared database — everyone sees the fresh data. |
| **2. Manual `Sync Data` Button** | `clerk` / `admin` selects **All (4 sources)** or any individual source in the **Live Data Feeds** card on `/dashboard` and clicks **Sync Data** (`POST /api/v1/sync/run`). | Pull fresh data immediately and auto-refresh Dashboard KPIs, charts, and aging buckets. |
| **3. CLI Sync / External Scheduler** | Run from `backend/`:<br>`uv run python scripts/sync_real_data.py --source all --limit 150`<br>*(Use `--source montgomery_md` for one source, or add `--reset` to wipe old transactional rows while keeping user accounts & chat history.)* | First-time bulk load, or scheduling via Windows Task Scheduler / Linux `cron` / cloud CronJob in production. |

*(Every sync is **idempotent** using collision-free per-source IDs, flows through the real cleaning/contract/reconciliation pipeline, and writes a `sync_real_data` entry to the **Compliance Audit Log**.)*

### Manual Batch Upload (`Upload CSV` in the top bar)
Real companies also receive spreadsheets/exports from ERPs or banks without APIs. Clicking **Upload CSV** (`clerk`/`admin`) accepts **CSV or JSON**:
- **Invoices:** `invoice_id,vendor,amount,due_date` *(optional: `status`, `notes`)*
- **Payments:** `payment_id,invoice_ref,payer_name,amount_paid,paid_on` *(optional: `source_file`)*
- Invalid rows never crash the batch — they are safely routed to `/quarantine` for review and reprocessing.

---

## How to Use the App (Page-by-Page Guide)

| Page / Feature | Who Uses It | What You Can View & Do |
| --- | --- | --- |
| **Login / Register** (`/login`, `/register`) | Everyone | Sign in with username or email, or register a new read-only `viewer` account. |
| **Executive Dashboard** (`/dashboard`) | All roles | Total Invoiced, Auto-Match Rate, Open Exposure, Active Exceptions, donut chart, 6-category exception breakdown, **Unpaid Invoice Aging** buckets (`not yet` → `120+`), **Live Data Feed** (`Auto-sync: every 24h` + **Sync NYC Data** for `clerk+`), Top Vendors, Last Run, and Recent Activity. |
| **Invoices Ledger** (`/invoices`) | All roles (`clerk+` edits) | Paginated invoice list (`15/page`), status filters (`All`, `Open`, `Matched`, `Exception`), search, due-date filters, detail drawer, create/edit, and batch upload. |
| **Bank Payments Ledger** (`/payments`) | All roles (`clerk+` edits) | Paginated bank payment records with search and paid-date filters; add individual payments or upload statement batches. |
| **Reconciliation Engine** (`/reconciliation`) | All roles (`clerk+` runs) | Side-by-side matched invoice ↔ payment pairs (`exact`, `normalised`, `manual`), confidence scores, run history, adjustable tolerance, **Run Reconciliation**, and **Manual Match**. |
| **Exceptions Queue** (`/exceptions`) | All roles (`clerk+` resolves) | Filterable queue by status, category, severity, and search; export CSV/JSON reports; resolve/dismiss items with notes. |
| **Data Quarantine** (`/quarantine`) | All roles (`clerk+` fixes) | Rows rejected by data contracts with exact field-level error reasons; edit JSON and reprocess or discard. |
| **Vendors Directory** (`/vendors`) | All roles (`clerk+` toggles) | Vendor volume, exposure, match rates, and **Do Not Contact** policy flag (badge for `viewer`, toggle button for `clerk`/`admin`, audit logged). |
| **Compliance Audit Log** (`/audit-log`) | `admin` only | Manage user roles/active status and inspect immutable logs of syncs, uploads, reconciliation runs, and manual changes. |
| **Ask AI Drawer** (top-right button) | All roles | Ask live database or docs questions; receives formatted **Summary / Key Details / Next Step** answers with tool/source badges, PII redaction, and **DB-persisted per-user chat history** (plus **Clear chat** button). |

### Typical Daily Workflow
1. **Sync / Upload:** Data arrives automatically every 24h (or `clerk` clicks **Sync NYC Data** / **Upload CSV**).
2. **Quarantine:** If any uploaded rows failed validation, `clerk` fixes and reprocesses them on `/quarantine`.
3. **Reconcile:** `clerk` reviews matches on `/reconciliation` (and creates manual matches if needed).
4. **Triage:** `clerk` resolves mismatches on `/exceptions` and flags disputed vendors **Do Not Contact** on `/vendors`.
5. **Monitor & Ask:** `viewer` / Finance Leads monitor `/dashboard` aging & KPIs, download reports, and query **Ask AI**.
6. **Audit:** `admin` reviews user permissions and compliance records on `/audit-log`.

---

## AI Assistant (`Ask AI`) & Optional Live LLM Setup

The assistant uses a **bounded agent loop** with:
- **5 read-only tools** (strict Pydantic validation): `count_invoices_by_status`, `get_invoice`, `list_open_exceptions`, `dashboard_summary`, `search_docs` (hybrid BM25 + TF-IDF RAG over `docs/`).
- **Structured executive answers:** Prompts enforce **Summary → Key Details → Next Step**, rendered safely in the UI with bold text, inline code, and bullet lists.
- **Guardrails & PII protection:** Blocks prompt injections and secret leakage; redacts emails, phone numbers, card numbers, and PANs *before* calling the LLM, writing traces, or saving chat history.
- **Persistent per-user chat history:** Stored in the `assistant_messages` table (`GET /api/v1/assistant/history`, `DELETE /api/v1/assistant/history`) — only PII-redacted text is persisted, and each user sees only their own conversation.
- **Gateway controls:** Small/strong model routing, SHA-256 response caching, daily cost budget (`LLM_DAILY_BUDGET`), and JSONL tracing.

### Works Offline by Default — Or Connect a Live LLM
By default (`LLM_PROVIDER=offline`), ReconFlow uses a deterministic zero-key stand-in. To enable a live LLM (e.g., **Groq** free tier, OpenAI, Gemini, OpenRouter, or local Ollama), update `.env` and restart the backend:

```ini
# Example: Groq (OpenAI-compatible endpoint)
LLM_PROVIDER=openai
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=qwen/qwen3.8-27b
LLM_STRONG_MODEL=openai/gpt-oss-120b
GROQ_API_KEY=<your-key>
PROMPT_VERSION=v1
LLM_DAILY_BUDGET=1.0
LLM_CACHE_MAX_ENTRIES=500
LLM_CACHE_TTL_SECONDS=3600
```
*(Never commit `.env` or API keys. `.gitignore` excludes `.env`, `secrets/`, and `logs/`.)*

---

## MCP Server (`backend/mcp_server.py`)

ReconFlow includes a standalone read-only **Model Context Protocol (MCP)** server over `stdio` so external AI clients (Claude Desktop, Cursor, Copilot, etc.) can safely query ReconFlow without custom API wrappers:

```powershell
cd backend
uv run python mcp_server.py
```

### Exposed MCP Tools (8 total)
- `count_invoices_by_status(status)` — live counts by `open`, `matched`, or `exception`
- `get_invoice(invoice_id)` — single invoice lookup (e.g., `INV-2538661`)
- `list_open_exceptions(category?, limit?)` — active reconciliation exceptions
- `dashboard_summary()` — live KPIs, match rate, and open exposure
- `search_docs(query, k?)` — hybrid RAG over `docs/`
- `list_data_sources()` — lists all 4 live external public connectors
- `preview_data_source(source, limit?)` — live read-only preview of any source (`nyc_hpd`, `montgomery_md`, `college_station_tx`, `cook_county_il`)
- `preview_nyc_invoices(limit?)` — live read-only preview of NYC Open Data (`emrz-5p35` + `mdbu-nrqn`)

*(Logs are redirected to `stderr` so `stdio` JSON-RPC on `stdout` stays clean. Note: MCP is an on-demand interface for AI clients — scheduled daily DB updates are handled by `RealDataSyncService` / `sync_real_data.py`.)*

---

## Machine Learning (`ml/`): Why It Exists & How to Run It

### Why ML Exists Here
ML **does not replace matching**. It answers one **early-warning question** at invoice ingestion — *before* the bank payment arrives:
> *"Based on historical vendor behavior, amount, and due date, how likely is this invoice to end up in the exception queue?"*

This lets AP clerks proactively check risky invoices upfront instead of waiting for reconciliation failures.

### Do You Retrain Every Time New Data Arrives?
**No.**
- **Scoring (prediction):** Runs instantly on new invoices using the already-saved model (`ml/models/final.joblib`).
- **Retraining:** Run only **periodically** (monthly/quarterly) or when **PSI drift alerts** fire (`ml/src/recon_ml/drift.py`).
- **Safety gates:** `recon_ml.train` uses chronological `train` / `valid` / `holdout` splits and **refuses to promote** a model unless data readiness (`>= 200` rows, `>= 20` positives) and baseline gates pass. When promoted, it atomically swaps `ml/models/final.joblib` and the API hot-reloads it with zero restart.

### Commands to Run ML (`ml/`)

1. **Read-only Data-Reasoning Report (stdlib only, no extra packages needed):**
   ```powershell
   cd ml
   python scripts/reasoning_report.py
   ```
   Reports invoice counts, label balance, status consistency, chronological split, leak suspects (`invoices.status`), rule baselines, and per-vendor recall slices.

2. **Train, Evaluate, Gate & Promote the Risk Model:**
   ```powershell
   cd ml
   $env:PYTHONPATH = "src"
   # Optional on Windows to avoid MAX_PATH limits:
   $env:UV_PROJECT_ENVIRONMENT = "C:\venvs\recon-ml"
   uv sync --extra risk
   uv run python -m recon_ml.train
   ```
   *(Set `MLFLOW_ENABLED=true` to log experiment runs to MLflow. Uncalibrated `class_weight="balanced"` scores surface a `score_warning` so they are never shown as raw `%` probabilities.)*

3. **Data readiness note:** Real production accuracy improves significantly once `received_on`, `has_po` / `po_number`, `line_count`, and vendor `origin` (`domestic`/`import`) are added to the schema — see [`docs/problem-card.md`](docs/problem-card.md).

---

## API Highlights

All errors use one standardized envelope: `{"error": {"code": "...", "message": "...", "details": [...]}}`.

| Method | Endpoint | Min Role | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` · `/ready` · `/metrics` | Public | Liveness, readiness, and Prometheus metrics |
| `POST` | `/api/v1/auth/register` · `/login` · `/token` | Public | Register `viewer` or issue JWT bearer token |
| `GET`/`PATCH` | `/api/v1/auth/users` | `admin` | List users, update roles & active status |
| `GET`/`POST`/`PATCH` | `/api/v1/invoices` (`+/upload`) | `viewer` / `clerk` | Paginated ledger, CRUD, CSV/JSON batch upload |
| `GET`/`POST`/`PATCH` | `/api/v1/payments` (`+/upload`) | `viewer` / `clerk` | Paginated payments, CRUD, CSV/JSON batch upload |
| `POST` | `/api/v1/reconcile/run` · `/manual-match` | `clerk` | Run 6-rule matching engine / link manual pairs |
| `GET`/`PATCH` | `/api/v1/exceptions` (`+/export`) | `viewer` / `clerk` | Triage, resolve/dismiss, export CSV/JSON |
| `GET`/`POST` | `/api/v1/pipeline/quarantine` | `viewer` / `clerk` | Inspect, edit, reprocess, or discard bad rows |
| `GET`/`PATCH` | `/api/v1/vendors` (`/{id}`) | `viewer` / `clerk` | Counterparty metrics & `do_not_contact` toggle |
| `GET` | `/api/v1/dashboard/summary` · `/charts` · `/aging` | `viewer` | Live KPIs, charts, and unpaid aging buckets |
| `GET`/`POST` | `/api/v1/sync/status` · `/run` | `viewer` / `clerk` | Auto-sync status & manual NYC Open Data sync |
| `POST`/`GET`/`DELETE` | `/api/v1/assistant/ask` · `/history` | `viewer` | AI Assistant Q&A + per-user redacted chat history |
| `GET`/`POST` | `/api/v1/invoices/score/status` · `/score` | `viewer` | Advisory ML risk score (`503` until promoted) |

---

## Testing, Build & Production Notes

- **Backend test suite (`backend/`):**
  ```powershell
  uv run pytest -q
  ```
  Covers auth/RBAC, cleaning/contracts/quarantine, 6-rule reconciliation & idempotency, AI assistant guardrails/history/cache/budget, aging & vendor DNC, daily sync scheduler, observability/JSON logs/traces/metrics, strict staging/prod config, least-privilege DB roles & IAM policy, and release/recovery helpers (**76 tests**).
- **Frontend production build (`frontend/`):**
  ```powershell
  npm.cmd run build   # runs `tsc -b && vite build`
  ```
- **Docker Compose (optional, requires Docker Desktop):**
  Set `DB_PASSWORD`, `APP_DB_PASSWORD`, and `JWT_SECRET` in `.env`, then run `docker compose up --build`.
  Includes isolated internal DB network, `migrate` job, hardened non-root Dockerfiles, and least-privilege PostgreSQL grants (`audit_logs` append-only via `python -m app.db.roles`).
- **Observability & Incident Docs:** Structured JSON logs with trace IDs, Prometheus `/metrics`, OpenTelemetry tracing, alert rules (`deploy/observability/alerts.yml`), and runbook (`docs/observability/runbook.md`).

---

## Repository Structure & Documentation

```text
invoice-reconciliation-app/
├── start-backend.ps1 / .sh     # One-command backend bootstrap & server start
├── start-frontend.ps1 / .sh    # One-command frontend bootstrap & dev server start
├── backend/
│   ├── mcp_server.py           # Read-only MCP stdio server (6 tools)
│   ├── scripts/sync_real_data.py # CLI real-data sync (NYC Open Data)
│   ├── migrations/             # Alembic migrations (incl. vendor DNC & chat history)
│   ├── src/app/
│   │   ├── api/v1/             # auth, vendors, invoices, payments, reconciliation,
│   │   │                       # exceptions, pipeline, dashboard, assistant, sync, scoring
│   │   ├── core/               # config, secrets, database, security, observability, recovery
│   │   ├── db/                 # SQLAlchemy Core schema (10 tables), roles, seeder
│   │   ├── repositories/       # SQL repositories (SQLite & PostgreSQL)
│   │   └── services/           # cleaning, contract, ingestion, nyc_open_data,
│   │                           # sync_scheduler, reconciliation, exception, dashboard, export
│   └── tests/                  # pytest suite (76 tests)
├── frontend/                   # React 18 + TypeScript + Vite 6 UI
│   └── src/
│       ├── api/                # Typed REST clients (incl. assistantApi, syncApi)
│       ├── components/         # AssistantDrawer, RealDataSyncCard, AgingBucketsCard, modals
│       └── pages/              # Dashboard, Invoices, Payments, Reconciliation,
│                               # Exceptions, Quarantine, Vendors, Audit Log
├── ml/                         # Separate ML, drift & agentic RAG package
│   ├── prompts/                # Versioned structured prompts (agent_v1.txt, agent_v2.txt)
│   ├── scripts/                # reasoning_report.py (read-only audit)
│   └── src/recon_ml/           # features, pipeline, evaluate, train, serve, drift, registry + llm/
├── deploy/                     # IAM least-privilege policy & Prometheus alerts
├── docs/                       # Architecture, API spec, contracts, problem-card, cloud & runbook
└── docker-compose.yml          # Hardened multi-service stack
```

### Further Reading
- [`docs/architecture.md`](docs/architecture.md) — Layer boundaries & RBAC model
- [`docs/api-spec-v1.md`](docs/api-spec-v1.md) — Endpoint contracts & error envelope
- [`docs/data-contracts.md`](docs/data-contracts.md) — Cleaning, validation & quarantine rules
- [`docs/problem-card.md`](docs/problem-card.md) — ML problem framing, leaks, baselines & readiness
- [`docs/cloud/environments.md`](docs/cloud/environments.md) — Environment promotion & cloud mapping
- [`docs/observability/runbook.md`](docs/observability/runbook.md) — Operational alerts & incident response
- [`ml/README.md`](ml/README.md) — ML & RAG package guide
