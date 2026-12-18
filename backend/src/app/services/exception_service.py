"""Exception triage workflow and resolution service."""
from typing import Any

from fastapi import HTTPException

from app.models.reconciliation import ExceptionUpdateIn
from app.repositories.audit_repo import AuditRepository
from app.repositories.reconciliation_repo import ReconciliationRepository


class ExceptionService:
    """Manages listing, reviewing, resolving, and dismissing reconciliation exceptions."""

    def __init__(self, recon_repo: ReconciliationRepository, audit_repo: AuditRepository):
        self.recon_repo = recon_repo
        self.audit_repo = audit_repo

    def list_exceptions(
        self,
        *,
        status: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        search: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.recon_repo.list_exceptions(
            status=status,
            category=category,
            severity=severity,
            search=search,
        )

    def get_exception(self, exception_id: int) -> dict[str, Any]:
        row = self.recon_repo.get_exception(exception_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Exception {exception_id} not found")
        return row

    def update_exception(
        self,
        exception_id: int,
        payload: ExceptionUpdateIn,
        actor_user_id: int | None,
    ) -> dict[str, Any]:
        updated = self.recon_repo.update_exception(
            exception_id=exception_id,
            status=payload.status,
            resolution_note=payload.resolution_note,
            mark_invoice_matched=payload.mark_invoice_matched,
            actor_user_id=actor_user_id,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Exception {exception_id} not found")

        self.audit_repo.log(
            user_id=actor_user_id,
            action=f"exception_{payload.status}",
            entity_type="exception",
            entity_id=str(exception_id),
            summary=payload.resolution_note or f"Marked exception #{exception_id} as {payload.status}",
        )
        return updated
