# Feature Analysis — Invoice & Payment Reconciliation App

## Core Problem
Finance and operations teams need to match issued invoices against incoming/outgoing bank statement payments, detect discrepancies automatically, quarantine malformed source rows, and resolve exceptions with a full audit trail.

## Phased Delivery Roadmap
1. **Phase 1 (Foundation):** Database schema, Alembic migrations, config, standardized errors, registration/login with JWT & RBAC (`viewer`, `clerk`, `admin`).
2. **Phase 2 (Core Data & Ingestion):** Vendors, Invoices, Payments APIs, Pydantic + Pandera data contracts, data cleaning, idempotent upserts, and quarantine capture.
3. **Phase 3 (Reconciliation & Analytics):** 6-rule SQL + fuzzy matching engine, exception workflow & manual matching, audit logs, dashboard KPIs, and CSV/JSON exports.
4. **Phase 4 (Frontend UI):** React + TypeScript SPA with auth pages, executive dashboard, ledgers, reconciliation runner, exception queue, quarantine inspector, and audit viewer.
