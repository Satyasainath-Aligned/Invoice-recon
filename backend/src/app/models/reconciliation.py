"""Pydantic schemas for reconciliation runs, matches, exceptions, and dashboard analytics."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ExceptionCategory = Literal[
    "missing_payment",
    "unknown_reference",
    "reference_format",
    "value_mismatch",
    "duplicate",
    "name_mismatch",
]
ExceptionSeverity = Literal["low", "medium", "high"]
ExceptionStatus = Literal["open", "under_review", "resolved", "dismissed"]
MatchType = Literal["exact", "normalised", "manual", "partial"]


class ReconcileRunRequest(BaseModel):
    """Optional configuration when triggering a reconciliation run."""

    model_config = ConfigDict(extra="forbid")
    tolerance: float = Field(default=0.5, ge=0.0, le=1000.0)


class ReconcileRunOut(BaseModel):
    """Summary of a single reconciliation execution."""

    run_id: int
    triggered_by: int | None = None
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    total_invoices: int
    total_payments: int
    matched_count: int
    exception_count: int


class MatchOut(BaseModel):
    """Linked invoice-to-payment reconciliation match record."""

    match_id: int
    run_id: int | None = None
    invoice_id: str
    payment_id: str
    vendor: str
    payer_name: str
    invoice_amount: float
    amount_paid: float
    match_type: MatchType
    matched_amount: float
    confidence: float
    created_by: int | None = None
    created_at: datetime


class ManualMatchIn(BaseModel):
    """Clerk action to manually link an invoice and a bank payment."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    invoice_id: str = Field(min_length=1, max_length=20)
    payment_id: str = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=500)


class ExceptionOut(BaseModel):
    """Flagged reconciliation exception item."""

    exception_id: int
    run_id: int | None = None
    category: ExceptionCategory
    severity: ExceptionSeverity
    status: ExceptionStatus
    invoice_id: str | None = None
    payment_id: str | None = None
    detail: str
    resolution_note: str | None = None
    assigned_to: int | None = None
    resolved_by: int | None = None
    resolved_at: datetime | None = None
    created_at: datetime


class ExceptionUpdateIn(BaseModel):
    """Clerk action to update or resolve a flagged exception."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: Literal["under_review", "resolved", "dismissed"]
    resolution_note: str | None = Field(default=None, max_length=1000)
    mark_invoice_matched: bool = False


class StatusBreakdownItem(BaseModel):
    status: str
    count: int
    amount: float


class ExceptionBreakdownItem(BaseModel):
    category: str
    open_count: int
    total_count: int


class DashboardSummaryOut(BaseModel):
    """Top-level executive KPIs for the dashboard."""

    total_invoices: int
    total_payments: int
    total_invoiced_amount: float
    total_payments_amount: float
    matched_invoices: int
    open_invoices: int
    exception_invoices: int
    match_rate_percent: float
    open_exposure_amount: float
    active_exceptions_count: int
    high_severity_exceptions: int = 0
    medium_severity_exceptions: int = 0
    low_severity_exceptions: int = 0
    quarantine_pending_count: int
    last_run: ReconcileRunOut | None = None


class DashboardChartsOut(BaseModel):
    """Aggregated datasets for dashboard charts."""

    invoice_status_breakdown: list[StatusBreakdownItem]
    exception_category_breakdown: list[ExceptionBreakdownItem]
    top_vendors: list[dict]


class AgingBucketOut(BaseModel):
    """One unpaid-invoice aging bucket."""

    label: str
    count: int
    amount: float
    invoice_ids: list[str]


class DashboardAgingOut(BaseModel):
    """Live unpaid-invoice aging report (CR-24 buckets)."""

    as_of: str
    total_unpaid_count: int
    total_unpaid_amount: float
    over_90_count: int
    buckets: list[AgingBucketOut]


class AuditLogOut(BaseModel):
    """Immutable audit log entry."""

    log_id: int
    user_id: int | None = None
    actor_username: str | None = None
    action: str
    entity_type: str
    entity_id: str
    summary: str
    created_at: datetime
