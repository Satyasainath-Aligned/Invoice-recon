# ReconFlow — Invoice & Payment Reconciliation Platform

**ReconFlow** is a full-stack financial reconciliation application that matches issued invoices against bank statement payments, flags discrepancies across six deterministic and fuzzy rules, isolates malformed source rows into a quarantine queue, and provides an executive dashboard with role-based access control (RBAC) and an immutable audit trail.

---

## Tech Stack & Components Used

### 1. Frontend (`frontend/`)
- **Core Stack:** React 18, TypeScript, Vite 6, React Router v6, `lucide-react` icons, and custom design-system CSS (`Inter` + tabular monospace `JetBrains Mono`).
- **API Client & Auth Context:**
  - `src/api/client.ts`: Centralized `fetch` wrapper with JWT Bearer injection, `401` session handling, query builder, and structured `ApiClientError` parsing.
  - `src/api/{auth,dashboard,invoices,payments,reconciliation,exceptions,pipeline}Api.ts`: Typed endpoint modules.
  - `src/context/AuthContext.tsx`: Persistent session hydration, login/register/logout, and `hasRole("viewer" | "clerk" | "admin")` helper.
- **Layout & Shared UI Components (`src/components/`):**
  - `layout/AppLayout.tsx` & `layout/ProtectedRoute.tsx`: 240px grouped sidebar with live Exceptions & Quarantine pill badges, role-gated top actions (`Upload CSV`, `Run Reconciliation`), and RBAC route guards.
  - `common/`: `DataTable`, `Pagination`, `StatusBadge`, `FileDropzone`, `ErrorBanner`, `ConfirmModal`.
  - `dashboard/`: `KpiCard`, `ReconciliationChart` (SVG donut), `ExceptionBreakdownChart` (6-category bars), `RecentActivityFeed`.
  - `invoices/` & `payments/`: `InvoiceFormModal`, `InvoiceDetailDrawer` (slide-over editor), `PaymentUploadModal` (drag-and-drop CSV/JSON ingestion with quarantine link).
  - `reconciliation/`: `ExceptionResolutionModal`, `ManualMatchModal` (link open invoices to orphan bank payments).
- **Pages (`src/pages/`):**
  - `LoginPage` & `RegisterPage` (split-screen auth)
  - `DashboardPage` (KPIs, charts, top vendors scorecard, last run & activity feed)
  - `InvoicesPage` & `PaymentsPage` (paginated, filterable ledgers)
  - `ReconciliationPage` (run engine, inspect side-by-side matched pairs, manual match)
  - `ExceptionsPage` (triage queue + CSV/JSON export)
  - `IngestionQuarantinePage` (inspect validation errors, edit JSON & reprocess or discard)
  - `VendorsPage` (counterparty match-rate scorecard)
  - `AuditLogPage` (Admin-only RBAC user manager + system audit trail)

### 2. Backend (`backend/`)
- **Core Stack:** FastAPI, Pydantic v2, SQLAlchemy 2.0 Core, Alembic, PyJWT (`HS256`), Uvicorn, and `pytest`.
- **Core Infrastructure (`src/app/core/`):**
  - `config.py`: `.env` loader, `DATABASE_URL`, `JWT_SECRET`, `CORS_ORIGINS`.
  - `database.py`: SQLAlchemy engine factory with SQLite `PRAGMA foreign_keys = ON` and PostgreSQL `psycopg` support.
  - `security.py`: PBKDF2-HMAC-SHA256 password hashing (200k iterations + random salt), JWT token issuance/decoding, active-user check, and `require_role` RBAC dependency.
  - `exceptions.py`: Standardized error envelope `{"error": {"code", "message", "details"}}` for HTTP & validation errors.
- **Database Schema & Migrations (`src/app/db/` & `migrations/`):**
  - 9 relational tables: `users`, `vendors`, `invoices`, `payments`, `reconciliation_runs`, `reconciliation_matches`, `exceptions`, `audit_logs`, `quarantine_records`.
  - `seed.py`: Idempotent CLI seeder for dev users (`admin`, `clerk`, `viewer`) and sample CSV datasets.
- **Repository Layer (`src/app/repositories/`):**
  - `user_repo.py`, `vendor_repo.py`, `invoice_repo.py`, `payment_repo.py`, `reconciliation_repo.py`, `audit_repo.py` — encapsulates all SQL queries, transactions, and SQLite/PostgreSQL `ON CONFLICT` upserts.
- **Service Layer (`src/app/services/`):**
  - `auth_service.py`: Registration (`viewer` default, duplicate checks), login (username or email), role/status updates.
  - `cleaning_service.py`: Whitespace trimming, currency symbol/comma stripping (`₹`, `$`, `,`), `DD/MM/YYYY` & `YYYY-MM-DD` date normalization, and timestamp deduplication.
  - `contract_service.py`: Pydantic row contracts + batch/column validation routing malformed rows to `quarantine_records`.
  - `ingestion_service.py`: CSV/JSON upload orchestration, idempotent upserts, quarantine reprocess & discard workflows.
  - `reconciliation_service.py`: Executes 6 SQL queries (`sql/recon/r1`–`r6`) + fuzzy vendor/payer `SequenceMatcher` similarity (`0.8` threshold), updates invoice statuses atomically, preserves manual decisions, and auto-resolves cleared exceptions.
  - `exception_service.py`, `dashboard_service.py`, `export_service.py`: Exception lifecycle, KPI/chart aggregations, and CSV/JSON exports.
- **Versioned REST API (`src/app/api/v1/`):**
  - `health.py`, `auth.py`, `vendors.py`, `invoices.py`, `payments.py`, `pipeline.py`, `reconciliation.py`, `exceptions.py`, `dashboard.py`.

### 3. Database & Sample Data (`database/`, `backend/data/samples/`)
- `database/init/01_schema.sql` & `02_seed_data.sql`: Reference DDL and seed SQL.
- `backend/data/samples/sample_invoices.csv` (30 invoices) & `sample_bank_payments.csv` (32 bank transactions exercising exact, normalised, missing, orphan, duplicate, amount-mismatch, and name-mismatch cases).

---

## Roles & Permissions (RBAC)

| Role | Capabilities |
| --- | --- |
| `viewer` | Default role on self-registration. Read-only access to Dashboard, Invoices, Payments, Vendors, Reconciliation Runs/Matches, Quarantine view, and Exception exports. |
| `clerk` | All `viewer` permissions plus creating/editing invoices & payments, uploading CSV/JSON files, reprocessing/discarding quarantined rows, running reconciliation, manually matching pairs, and resolving exceptions. |
| `admin` | All `clerk` permissions plus managing user roles/status and viewing the full Compliance Audit Log. |

---

## Running on Your Own System

### Prerequisites
- **Python 3.10+** (with `uv` or `pip`)
- **Node.js 20+** and `npm`
- *(Optional)* **Docker & Docker Compose** for one-command Postgres + Backend + Frontend startup

---

### Option A: Local Setup (Windows / macOS / Linux)

#### 1. Clone & Checkout the `dev` Branch
```bash
git clone -b dev https://github.com/Satyasainath-Aligned/Invoice-recon.git
cd Invoice-recon
```

#### 2. Environment Configuration
Create `.env` at the repository root from `.env.example`:
- **Windows (PowerShell):** `Copy-Item .env.example .env`
- **macOS / Linux:** `cp .env.example .env`

Open `.env` and set a strong `JWT_SECRET` (at least 32 characters). By default, `DATABASE_URL` uses SQLite (`database/db/dev.db`) so no external database installation is required. To use PostgreSQL instead, set:
```ini
DATABASE_URL=postgresql://app:secret@localhost:5432/reconcile_db
```

#### 3. Backend Setup, Migration & Seed (`backend/`)
```bash
cd backend
```

Create a virtual environment and install dependencies (pick **`uv`** or **`pip`**):
- **Using `uv`:**
  ```bash
  uv sync --group dev
  ```
- **Using standard Python `venv` + `pip` (Windows PowerShell):**
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\Activate.ps1
  pip install -e ".[dev]"
  ```
- **Using standard Python `venv` + `pip` (macOS / Linux):**
  ```bash
  python3 -m venv .venv
  source .venv/bin/activate
  pip install -e ".[dev]"
  ```

Run database migrations and load the demo users + sample datasets (30 invoices, 32 bank payments):
```bash
alembic upgrade head
python -m app.db.seed --with-samples
```

Default seeded accounts:
- `admin` / `AdminPass123!` (`admin`)
- `clerk` / `ClerkPass123!` (`clerk`)
- `viewer` / `ViewerPass123!` (`viewer`)

Start the FastAPI backend server:
```bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
```
- Swagger / OpenAPI docs: `http://127.0.0.1:8001/docs`
- Health check: `http://127.0.0.1:8001/health`

#### 4. Frontend Setup & Run (`frontend/`)
Open a **second terminal** at the repository root:
```bash
cd frontend
npm install
npm run dev
```
*(On Windows PowerShell if `npm.ps1` execution policy is restricted, run `npm.cmd install` and `npm.cmd run dev`.)*

Open **`http://127.0.0.1:5180`** in your browser. Vite automatically proxies `/api/*` requests to `http://127.0.0.1:8001` (override with `VITE_BACKEND_URL` if your backend runs on a different port).

---

### Option B: Docker Compose (Postgres + Backend + Frontend)
```bash
docker compose up --build
```
- Frontend: `http://localhost:5173`
- Backend API Docs: `http://localhost:8000/docs`

---

### Running Automated Tests & Build Checks
- **Backend (`backend/`):** `pytest -v` (runs all 14 integration & unit tests)
- **Frontend (`frontend/`):** `npm run build` (runs TypeScript check `tsc -b` + Vite production bundle)

---

## Documentation
- [`docs/architecture.md`](docs/architecture.md) — Layer boundaries & RBAC model
- [`docs/api-spec-v1.md`](docs/api-spec-v1.md) — Endpoint contracts & error envelope specification
- [`docs/data-contracts.md`](docs/data-contracts.md) — Cleaning rules, validation contracts & quarantine rules
- [`docs/feature-analysis.md`](docs/feature-analysis.md) — Feature breakdown & 4-phase delivery roadmap
