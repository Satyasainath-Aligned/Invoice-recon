# System Architecture: Invoice & Payment Reconciliation App

## Overview
A full-stack application unifying the core patterns from the Zero-to-Production invoice modules:
- **Backend (`backend/`)**: FastAPI REST API (`/api/v1`), SQLAlchemy Core schema + Alembic migrations, Repository pattern, Pydantic + Pandera data contracts, SQL + fuzzy reconciliation engine, and PBKDF2-SHA256 + JWT RBAC authentication.
- **Database (`database/`)**: SQLite (`dev.db`) for local development and PostgreSQL for production.
- **Frontend (`frontend/`)**: React + TypeScript + Vite SPA with typed API client, protected routes, dashboard analytics, upload/quarantine workflows, and exception resolution UI.

## Layer Boundaries
1. **API Layer (`src/app/api/v1/`)**: HTTP routing, request/response Pydantic validation, dependency-injected auth & roles. Contains zero SQL.
2. **Service Layer (`src/app/services/`)**: Business logic (auth, data contracts, cleaning, ingestion, reconciliation matching, exception triage, dashboard KPIs, exports).
3. **Repository Layer (`src/app/repositories/`)**: Encapsulates all SQLAlchemy queries and transactions.
4. **Schema & Migrations (`src/app/db/schema.py`, `migrations/`)**: Single source of truth for tables, foreign keys, check constraints, and indexes.

## Roles & Access Boundaries
- `viewer`: Default role on self-registration. Read-only access to dashboard, invoices, payments, vendors, reconciliation runs, and exception reports.
- `clerk`: All `viewer` permissions plus creating/updating invoices, uploading bank statements, running reconciliation, manually matching payments, and resolving exceptions.
- `admin`: All `clerk` permissions plus user role management and full system audit log access.
