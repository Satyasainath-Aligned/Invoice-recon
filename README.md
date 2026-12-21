# ReconFlow — Invoice & Payment Reconciliation Platform

**ReconFlow** is a full-stack financial reconciliation platform that matches issued invoices against bank statement payments, flags discrepancies across deterministic and fuzzy matching rules, isolates malformed source rows into a quarantine queue, and includes a separate `ml/` module for data reasoning, gated exception-risk prediction, and a grounded documentation assistant (RAG).

---

## Table of Contents
1. [What This Application Does](#what-this-application-does)
2. [Users, Roles & Use Cases](#users-roles--use-cases)
3. [What You Can View & Do on Each Page](#what-you-can-view--do-on-each-page)
4. [Repository Structure](#repository-structure)
5. [Running Locally](#running-locally)
6. [Running the ML & RAG Tools (`ml/`)](#running-the-ml--rag-tools-ml)
7. [API Highlights](#api-highlights)
8. [Testing & Build Checks](#testing--build-checks)
9. [Security & Production Notes](#security--production-notes)
10. [Documentation](#documentation)

---

## What This Application Does

Finance and accounts payable (AP) teams often struggle to reconcile messy bank statement exports against issued invoices. **ReconFlow** automates that lifecycle end to end:

1. **Ingest & Clean:** Upload CSV or JSON batches of invoices and bank payments. Incoming data is trimmed, currency-normalized, date-standardized (`YYYY-MM-DD` / `DD/MM/YYYY`), and deduplicated.
2. **Validate & Quarantine:** Records violating data contracts (bad IDs, negative amounts, missing vendors/dates) are routed into a **Quarantine** queue without breaking the valid batch.
3. **Reconcile (6 Rules, Idempotent):** Pairs invoices to bank payments using exact matches, reference normalization, fuzzy vendor/payer similarity, tolerance checks, duplicate detection, and orphan reference detection. Re-running reconciliation preserves previously resolved manual decisions.
4. **Triage & Audit:** Clerks investigate exceptions, manually link tricky invoice–payment pairs, export CSV/JSON reports, and every mutation is recorded in an immutable **Compliance Audit Log**.
5. **Advisory ML & RAG (`ml/`):** Kept cleanly outside `backend/` and `frontend/`, providing:
   - A read-only **data-reasoning report** (`ml/scripts/reasoning_report.py`) to inspect class imbalance, leaks, baselines, and vendor recall slices before modeling.
   - A **gated predictive risk pipeline** (`recon_ml`) that scores incoming invoices as an advisory ranking (never replacing deterministic matching) and refuses to deploy until minimum labeled data and baseline gates pass.
   - A **grounded RAG documentation assistant** (`POST /api/v1/assistant/ask`) backed by hybrid BM25 + TF-IDF cosine search over `docs/`, with automatic re-indexing when docs change, citation filtering, and an offline default requiring no API keys.

---

## Users, Roles & Use Cases

ReconFlow enforces role-based access control (**RBAC**) on both the API and the UI (`viewer < clerk < admin`). Self-registered users always start as `viewer`.

| Role | Typical User | Primary Use Cases | Can View | Can Modify |
| --- | --- | --- | --- | --- |
| **`viewer`** | Auditor, Finance Lead, Stakeholder | Monitor match rates, review open exposure, inspect ledgers, download exception reports | Dashboard, Invoices, Bank Payments, Reconciliation runs & matches, Exceptions, Quarantine, Vendors *(read-only banners explain restricted actions)* | Nothing (read-only; create/upload/run buttons are hidden and API rejects writes with `403`) |
| **`clerk`** | AP Specialist, Reconciliation Analyst | Upload invoice & bank CSV/JSON batches, fix/reprocess quarantined rows, run reconciliation, manually match pairs, resolve exceptions | Everything `viewer` can view | Create/edit invoices & payments, upload batches, reprocess/discard quarantine, run reconciliation, manual match, triage/resolve exceptions |
| **`admin`** | Finance Ops Admin, Platform Owner | Manage user accounts, assign roles, activate/deactivate users, inspect full compliance audit history | Everything `clerk` can view **plus** Compliance Audit Log & user directory | Everything `clerk` can modify **plus** update user roles and active/inactive status |

### Local Development Accounts
Run `python -m app.db.seed --with-samples` to create initial local accounts (`admin`, `clerk`, `viewer`) and sample data. No default passwords are documented here or displayed in the login UI.

To choose your own passwords, set these in your local `.env` (never commit `.env`):
```ini
SEED_ADMIN_PASSWORD=<strong-password>
SEED_CLERK_PASSWORD=<strong-password>
SEED_VIEWER_PASSWORD=<strong-password>
```
New users can also self-register at `/register` (accounts always start with the read-only `viewer` role).

> **Production safety:** `seed.py` refuses to use fallback dev passwords when `APP_ENV` is set to `prod` or `production`.

---

## What You Can View & Do on Each Page

| Page / Route | Who Uses It | What You See & Can Do |
| --- | --- | --- |
| **Login / Register** (`/login`, `/register`) | Everyone | Sign in with username or email, or register a new `viewer` account. No hardcoded passwords are shown in the UI. |
| **Executive Dashboard** (`/dashboard`) | All roles | KPI cards (match rate, open exposure, active exceptions, pending quarantine), reconciliation donut chart, 6-category exception breakdown, top vendors scorecard, last run summary, and recent activity feed. |
| **Invoices Ledger** (`/invoices`) | All roles (`clerk+` edits) | Paginated invoice list (`15/page`), filter pills (`All`, `Open`, `Matched`, `Exception`), search, due-date filters, and slide-over detail drawer. `clerk+` sees **New Invoice** and **Upload CSV/JSON**; `viewer` sees a read-only info banner. |
| **Bank Payments Ledger** (`/payments`) | All roles (`clerk+` edits) | Paginated bank transaction history with search and paid-date filters. `clerk+` can add payments or upload bank statement CSV/JSON batches. |
| **Reconciliation Engine** (`/reconciliation`) | All roles (`clerk+` runs) | Side-by-side matched invoice ↔ payment pairs (`exact`, `normalised`, `manual`), match confidence, and recent run history. `clerk+` can adjust dollar tolerance, run reconciliation, and create **Manual Matches** (also available from the top bar). |
| **Exceptions Queue** (`/exceptions`) | All roles (`clerk+` resolves) | Filterable queue by status, category, severity, and search; CSV and JSON report exports. `clerk+` can update status and attach resolution notes. |
| **Data Quarantine Inspector** (`/quarantine`) | All roles (`clerk+` fixes) | Inspect rows rejected by data contracts along with field-level error reasons. `clerk+` can edit raw JSON and reprocess or discard records. |
| **Vendors Directory** (`/vendors`) | All roles | Counterparty rollup showing invoice volume, exposure, and match rates per vendor. |
| **Compliance Audit Log** (`/audit-log`) | `admin` only | RBAC user management (role & status toggles) and immutable log of user mutations and automated reconciliation runs. |

---

## Repository Structure

```text
Invoice-recon/
├── backend/       # FastAPI REST API, JWT auth, RBAC, cleaning, contracts & reconciliation engine
│   ├── src/app/
│   │   ├── api/v1/        # auth, vendors, scoring, invoices, payments, pipeline, reconciliation, exceptions, dashboard, assistant
│   │   ├── core/          # config, database, security, standardized error handlers, ml_bridge
│   │   ├── db/            # SQLAlchemy Core schema (9 tables) & idempotent seeder
│   │   ├── models/        # Pydantic request/response contracts
│   │   ├── repositories/  # SQL data-access layer (SQLite & PostgreSQL)
│   │   └── services/      # auth, cleaning, contract, ingestion, reconciliation, exception, dashboard, export
│   ├── data/samples/      # sample_invoices.csv (30 rows) & sample_bank_payments.csv (32 rows)
│   ├── migrations/        # Alembic migrations
│   └── tests/             # pytest suite (48 unit, integration, contract & boundary tests)
├── frontend/      # React 18 + TypeScript + Vite 6 UI
│   └── src/
│       ├── api/           # Typed API clients & standardized error handling
│       ├── components/    # Common (ErrorBanner, DataTable, Pagination), layout, dashboard, modals
│       ├── context/       # AuthContext with 401 auto-logout & hasRole()
│       └── pages/         # Dashboard, Invoices, Payments, Reconciliation, Exceptions, Quarantine, Vendors, Audit Log
├── database/      # SQLite dev.db & reference SQL DDL/seed scripts
├── ml/            # Separate ML & RAG package (zero coupling back to backend/)
│   ├── models/            # Deployed model artifacts (git-ignored when trained)
│   ├── scripts/           # reasoning_report.py (stdlib-only, read-only SQLite audit)
│   ├── src/recon_ml/      # features, pipeline, evaluate, train, serve + llm/ (hybrid RAG)
│   ├── pyproject.toml     # Optional `risk` (scikit-learn/mlflow) & `llm` (anthropic/openai) extras
│   └── README.md          # ML-specific commands & Windows long-path notes
├── docs/          # Architecture, API spec, data contracts, feature analysis & problem-card.md
└── docker-compose.yml
```

---

## Running Locally

### Prerequisites
- **Python 3.10+** (with `uv` or `pip`)
- **Node.js 20+** and `npm`
- *(Optional)* **Docker & Docker Compose** (Postgres + Backend + Frontend)

### Option A: Local Setup (SQLite — Fastest Way to Start)

#### 1. Clone the `dev` branch
```bash
git clone -b dev https://github.com/Satyasainath-Aligned/Invoice-recon.git
cd Invoice-recon
```

#### 2. Configure `.env`
- **Windows (PowerShell):** `Copy-Item .env.example .env`
- **macOS / Linux:** `cp .env.example .env`

Set a strong `JWT_SECRET` (at least 32 characters). SQLite (`database/db/dev.db`) is used by default — no external database needed. For PostgreSQL, set:
```ini
DATABASE_URL=postgresql://app:secret@localhost:5432/reconcile_db
```

#### 3. Backend Setup, Migration, Seed & Run (`backend/`)
```powershell
cd backend
```

Create a virtual environment and install dependencies:
- **Using `uv`:** `uv sync --group dev`
- **Windows PowerShell (`pip`):**
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  pip install -e ".[dev]"
  ```
- **macOS / Linux (`pip`):**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -e ".[dev]"
  ```

Run migrations and seed dev users + sample data (`30` invoices, `32` bank payments):
```powershell
alembic upgrade head
python -m app.db.seed --with-samples
```

Start the FastAPI backend:
```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```
- Interactive OpenAPI / Swagger UI: `http://127.0.0.1:8001/docs`
- Health check: `http://127.0.0.1:8001/health`

#### 4. Frontend Setup & Run (`frontend/`)
Open a **second terminal**:
```powershell
cd frontend
npm install
npm run dev
```
*(If PowerShell blocks `npm.ps1`, use `npm.cmd install` and `npm.cmd run dev`.)*

Open **`http://127.0.0.1:5180`**. Vite proxies `/api`, `/health`, and `/ready` to `http://127.0.0.1:8001` (override with `VITE_BACKEND_URL`).

---

### Option B: Docker Compose (PostgreSQL + Backend + Frontend)
```bash
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API Docs: `http://localhost:8000/docs`

---

## Running the ML & RAG Tools (`ml/`)

All data reasoning, predictive modeling, and RAG assistant code live in [`ml/`](ml/README.md).

### 1. Read-Only Data-Reasoning Report (No Extra Packages Needed)
```powershell
cd ml
python scripts/reasoning_report.py
```
Reports label balance (excluding low-severity `reference_format` notices), `invoices.status` vs `exceptions` consistency, chronological split, leak suspects, non-degenerate rolling baseline metrics, and recall sliced by vendor.

### 2. Train, Evaluate, Gate & Promote the Risk Model
Requires optional `risk` extras (`pandas`, `scikit-learn`, `joblib`, `mlflow`):
```powershell
cd ml
$env:PYTHONPATH = "src"
# On Windows, keep the ML venv path short to avoid the 260-char MAX_PATH limit:
$env:UV_PROJECT_ENVIRONMENT = "C:\venvs\recon-ml"
uv sync --extra risk
uv run python -m recon_ml.train
```
- Uses dynamic chronological 3-way splits (`train` / `valid` / `holdout`) so cutoffs adapt as new data arrives.
- Refuses to promote if labeled data is too small (e.g., default seeded `dev.db` has 30 invoices and 0 `exceptions` rows) or if holdout metrics fall below the baseline gate.
- Atomically writes `ml/models/final.joblib`, `champion.json`, and `evaluation.json`; the running API hot-reloads the new model automatically via file `mtime_ns` with zero restart.
- Set `MLFLOW_ENABLED=true` to log runs to MLflow.

### 3. Documentation RAG Assistant (`POST /api/v1/assistant/ask`)
- Works **offline by default** (`LLM_PROVIDER=offline` — zero API keys, zero network, pure-stdlib BM25 + TF-IDF cosine hybrid search + RRF + citation filtering).
- Automatically re-indexes whenever `.md` files in `docs/` are added, edited, or deleted.
- To switch to a real LLM, install `ml`'s `llm` extras (`anthropic` / `openai`) and configure `.env`:
  ```ini
  LLM_PROVIDER=openai            # or anthropic
  LLM_MODEL=llama3.2             # e.g. Ollama local model
  LLM_BASE_URL=http://localhost:11434/v1
  ```

---

## API Highlights

All errors use a single standardized JSON envelope: `{"error": {"code": "...", "message": "...", "details": [...]}}`.

| Method | Endpoint | Min Role | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | Public | Liveness check |
| `POST` | `/api/v1/auth/register` | Public | Create a new `viewer` account |
| `POST` | `/api/v1/auth/login` / `/token` | Public | Issue JWT bearer token (JSON or OAuth2 form) |
| `GET` | `/api/v1/auth/me` | `viewer` | Current authenticated user profile |
| `GET`/`PATCH` | `/api/v1/auth/users` | `admin` | List users, update roles & active status |
| `GET`/`POST`/`PATCH` | `/api/v1/invoices` | `viewer` / `clerk` | Paginated ledger, create, update, CSV/JSON upload (`/upload`) |
| `GET`/`POST` | `/api/v1/payments` | `viewer` / `clerk` | Paginated payments ledger, create, CSV/JSON upload (`/upload`) |
| `POST` | `/api/v1/reconcile/run` | `clerk` | Run idempotent 6-rule matching engine |
| `POST` | `/api/v1/reconcile/manual-match` | `clerk` | Manually link an invoice to a bank payment |
| `GET`/`PATCH` | `/api/v1/exceptions` | `viewer` / `clerk` | Triage queue, resolve/dismiss, export (`/export?format=csv\|json`) |
| `GET`/`POST` | `/api/v1/pipeline/quarantine` | `viewer` / `clerk` | Inspect, reprocess, or discard quarantined records |
| `GET` | `/api/v1/dashboard/summary` | `viewer` | KPI metrics, chart breakdowns, last run summary |
| `GET` | `/api/v1/invoices/score/status` | `viewer` | Risk model deployment & calibration status |
| `POST` | `/api/v1/invoices/score` | `viewer` | Advisory pre-match risk score (`503` until a gated model is promoted) |
| `POST` | `/api/v1/assistant/ask` | `viewer` | Grounded RAG answer over `docs/` with source citations |

---

## Testing & Build Checks

- **Backend tests (`backend/`):**
  ```powershell
  pytest -q
  ```
  Runs **48 tests** covering auth/RBAC, cleaning/contracts/quarantine, reconciliation & idempotency, exports, ML gates & rolling window boundaries, RAG table chunking/auto-reindexing/citation filtering, and API validation limits.
- **Frontend build (`frontend/`):**
  ```powershell
  npm run build   # runs `tsc -b && vite build` (use `npm.cmd run build` on restricted PowerShell)
  ```

---

## Security & Production Notes

- **No exposed UI credentials:** Hardcoded demo passwords have been removed from `LoginPage.tsx`.
- **Tightened CORS:** Explicit method whitelist (`GET`, `POST`, `PATCH`, `OPTIONS`) and headers (`Authorization`, `Content-Type`) controlled via `CORS_ORIGINS`.
- **Friendly UI errors:** `ErrorBanner.tsx` strips raw `body.` prefixes from `422` validation fields and shows clear actionable sentences for `403` and non-JSON/unexpected responses.
- **Deterministic core preserved:** Exact, normalised, duplicate, and value-mismatch reconciliation stays rule-based; ML is strictly an advisory pre-match ranking signal.
- **Calibration honesty:** Uncalibrated `class_weight="balanced"` scores are flagged with `score_warning` so they are never displayed as `%` probabilities.
- **Data readiness note:** Prior to training a production model, capture `received_on`, `has_po` / `po_number`, `line_count`, and vendor `origin` (`domestic` / `import`) in the schema — see [`docs/problem-card.md`](docs/problem-card.md).

---

## Documentation
- [`docs/architecture.md`](docs/architecture.md) — Layer boundaries & RBAC model
- [`docs/api-spec-v1.md`](docs/api-spec-v1.md) — Endpoint contracts & error envelope specification
- [`docs/data-contracts.md`](docs/data-contracts.md) — Cleaning rules, validation contracts & quarantine rules
- [`docs/feature-analysis.md`](docs/feature-analysis.md) — Feature breakdown & delivery roadmap
- [`docs/problem-card.md`](docs/problem-card.md) — ML problem framing, leaks, baseline, fairness & readiness checklist
- [`ml/README.md`](ml/README.md) — ML & RAG package guide
