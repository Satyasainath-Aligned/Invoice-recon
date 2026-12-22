"""Dashboard KPI, chart aggregation, and activity feed service."""
from datetime import date
from typing import Any

from app.repositories.audit_repo import AuditRepository
from app.repositories.reconciliation_repo import ReconciliationRepository


class DashboardService:
    """Provides summary metrics, chart series, and recent activity for the dashboard UI."""

    def __init__(self, recon_repo: ReconciliationRepository, audit_repo: AuditRepository):
        self.recon_repo = recon_repo
        self.audit_repo = audit_repo

    def get_summary(self) -> dict[str, Any]:
        return self.recon_repo.dashboard_summary()

    def get_charts(self) -> dict[str, Any]:
        return self.recon_repo.dashboard_charts()

    def get_aging(self, as_of: date | None = None) -> dict[str, Any]:
        return self.recon_repo.dashboard_aging(as_of=as_of)

    def get_recent_activity(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.audit_repo.list_recent(limit=limit, offset=0)

    def get_audit_logs(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        return self.audit_repo.list_recent(limit=limit, offset=offset)
