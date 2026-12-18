# API Specification v1 — Invoice & Payment Reconciliation

## Error Contract (Every Error Response)
```json
{
  "error": {
    "code": "validation_error",
    "message": "The request is not valid",
    "details": [
      {"field": "body.email", "problem": "value is not a valid email address"}
    ]
  }
}
```
Codes: `bad_request` (400), `unauthorized` (401), `forbidden` (403), `not_found` (404), `conflict` (409), `validation_error` (422).

## Phase 1 Endpoints (Health & Auth)
| Method & Path | Role | Purpose | Success |
| --- | --- | --- | --- |
| `GET /health` | Public | Liveness check | `200 {"status": "ok"}` |
| `GET /ready` | Public | Database connectivity readiness check | `200 {"status": "ready", "database": "ok"}` |
| `POST /api/v1/auth/register` | Public | Register a new account (assigned `viewer` role) | `201 UserOut` |
| `POST /api/v1/auth/login` | Public | JSON login returning JWT bearer token + user | `200 TokenOut` |
| `POST /api/v1/auth/token` | Public | OAuth2 form login for OpenAPI Swagger Authorize | `200 TokenOut` |
| `GET /api/v1/auth/me` | Authenticated | Current logged-in user profile | `200 UserOut` |
| `GET /api/v1/auth/users` | `admin` | List registered users | `200 list[UserOut]` |
| `PATCH /api/v1/auth/users/{user_id}/role` | `admin` | Update a user's role (`viewer`/`clerk`/`admin`) | `200 UserOut` |
| `PATCH /api/v1/auth/users/{user_id}/status` | `admin` | Activate or deactivate a user | `200 UserOut` |

## Phase 2 Endpoints (Vendors, Invoices, Payments & Pipeline)
| Method & Path | Role | Purpose | Success |
| --- | --- | --- | --- |
| `GET /api/v1/vendors` | `viewer` | List vendors with invoice counts and totals | `200 list[VendorSummary]` |
| `GET /api/v1/vendors/{vendor_id}` | `viewer` | Single vendor summary | `200 VendorSummary` |
| `GET /api/v1/invoices` | `viewer` | Paginated, filterable invoices (`status`, `vendor`, `search`, `due_from`, `due_to`) | `200 InvoicePage` |
| `GET /api/v1/invoices/{invoice_id}` | `viewer` | Single invoice detail | `200 InvoiceOut` |
| `POST /api/v1/invoices` | `clerk` | Create invoice (`201` + `Location` header; `409` if duplicate) | `201 InvoiceOut` |
| `PATCH /api/v1/invoices/{invoice_id}` | `clerk` | Update invoice `status`, `amount`, or `notes` (`400` if empty) | `200 InvoiceOut` |
| `POST /api/v1/invoices/upload` | `clerk` | Upload CSV/JSON invoice batch through cleaner + contract + quarantine | `200 IngestJobOut` |
| `GET /api/v1/payments` | `viewer` | Paginated, filterable bank payments (`search`, `paid_from`, `paid_to`) | `200 PaymentPage` |
| `GET /api/v1/payments/{payment_id}` | `viewer` | Single payment detail | `200 PaymentOut` |
| `POST /api/v1/payments` | `clerk` | Record single bank payment (`201` + `Location`; `409` if duplicate) | `201 PaymentOut` |
| `POST /api/v1/payments/upload` | `clerk` | Upload CSV/JSON bank statement batch with contract + quarantine | `200 IngestJobOut` |
| `GET /api/v1/pipeline/quarantine` | `viewer` | List quarantined rows (`status`, `source_type`) | `200 list[QuarantineOut]` |
| `POST /api/v1/pipeline/quarantine/{id}/reprocess` | `clerk` | Re-validate corrected payload and load into database | `200 QuarantineOut` |
| `POST /api/v1/pipeline/quarantine/{id}/discard` | `clerk` | Mark a quarantined row as discarded | `200 QuarantineOut` |
| `GET /api/v1/pipeline/status` | `viewer` | Record counts and quarantine queue summary | `200 PipelineStatusOut` |

## Phase 3 Endpoints (Reconciliation, Exceptions & Dashboard)
| Method & Path | Role | Purpose | Success |
| --- | --- | --- | --- |
| `POST /api/v1/reconcile/run` | `clerk` | Run all 6 SQL + fuzzy matching rules idempotently | `200 ReconcileRunOut` |
| `GET /api/v1/reconcile/runs` | `viewer` | List reconciliation run history | `200 list[ReconcileRunOut]` |
| `GET /api/v1/reconcile/matches` | `viewer` | List linked invoice-to-payment matches (`match_type` filter) | `200 list[MatchOut]` |
| `POST /api/v1/reconcile/manual-match` | `clerk` | Manually link an invoice and payment, resolving open missing/orphan flags | `200 MatchOut` |
| `GET /api/v1/exceptions` | `viewer` | List flagged exceptions (`status`, `category`, `severity`, `search`) | `200 list[ExceptionOut]` |
| `GET /api/v1/exceptions/export` | `viewer` | Download filtered exceptions as CSV or JSON (`format=csv\|json`) | `200 text/csv \| JSON` |
| `GET /api/v1/exceptions/{exception_id}` | `viewer` | Retrieve single exception | `200 ExceptionOut` |
| `PATCH /api/v1/exceptions/{exception_id}` | `clerk` | Review, resolve, or dismiss an exception (`mark_invoice_matched` option) | `200 ExceptionOut` |
| `GET /api/v1/dashboard/summary` | `viewer` | Top-level KPIs, match rate %, open exposure, active exceptions, last run | `200 DashboardSummaryOut` |
| `GET /api/v1/dashboard/charts` | `viewer` | Invoice status, exception category, and top vendor chart series | `200 DashboardChartsOut` |
| `GET /api/v1/dashboard/recent-activity` | `viewer` | Recent audit activity feed | `200 list[AuditLogOut]` |
| `GET /api/v1/dashboard/audit-logs` | `admin` | Full paginated audit trail | `200 list[AuditLogOut]` |
