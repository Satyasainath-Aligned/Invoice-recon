"""Executive dashboard KPI, chart, activity feed, and audit log endpoints."""
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from app.core.security import require_role
from app.models.reconciliation import AuditLogOut, DashboardAgingOut, DashboardChartsOut, DashboardSummaryOut

router = APIRouter(prefix="/dashboard", tags=["dashboard"])
VIEWER = [Depends(require_role("viewer"))]
ADMIN = [Depends(require_role("admin"))]


@router.get("/summary", response_model=DashboardSummaryOut, dependencies=VIEWER)
def dashboard_summary(request: Request) -> dict[str, Any]:
    """Return top-level financial KPIs and reconciliation metrics."""
    return request.app.state.dashboard_service.get_summary()


@router.get("/charts", response_model=DashboardChartsOut, dependencies=VIEWER)
def dashboard_charts(request: Request) -> dict[str, Any]:
    """Return status, exception category, and top vendor chart series."""
    return request.app.state.dashboard_service.get_charts()


@router.get("/aging", response_model=DashboardAgingOut, dependencies=VIEWER)
def dashboard_aging(
    request: Request,
    as_of: date | None = Query(default=None, description="Reference date (YYYY-MM-DD); defaults to today"),
) -> dict[str, Any]:
    """Return live unpaid-invoice aging buckets (not yet, 0-30, 31-60, 61-90, 91-120, 120+)."""
    return request.app.state.dashboard_service.get_aging(as_of=as_of)


@router.get("/recent-activity", response_model=list[AuditLogOut], dependencies=VIEWER)
def recent_activity(
    request: Request,
    limit: int = Query(15, ge=1, le=50),
) -> list[dict[str, Any]]:
    """Return recent system activity events for the dashboard feed."""
    return request.app.state.dashboard_service.get_recent_activity(limit=limit)


@router.get("/audit-logs", response_model=list[AuditLogOut], dependencies=ADMIN)
def audit_logs(
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> list[dict[str, Any]]:
    """Return full paginated audit trail (admin only)."""
    return request.app.state.dashboard_service.get_audit_logs(limit=limit, offset=offset)
