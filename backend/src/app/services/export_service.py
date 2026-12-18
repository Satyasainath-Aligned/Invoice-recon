"""CSV and JSON report export generation for reconciliation exceptions."""
import csv
import io
from typing import Any

from app.repositories.reconciliation_repo import ReconciliationRepository

EXPORT_FIELDS = [
    "exception_id",
    "category",
    "severity",
    "status",
    "invoice_id",
    "payment_id",
    "detail",
    "resolution_note",
    "created_at",
]


class ExportService:
    """Generates downloadable CSV and JSON exception reports."""

    def __init__(self, recon_repo: ReconciliationRepository):
        self.recon_repo = recon_repo

    def exceptions_as_csv(
        self,
        *,
        status: str | None = None,
        category: str | None = None,
    ) -> str:
        rows = self.recon_repo.list_exceptions(status=status, category=category)
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=EXPORT_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field) or "" for field in EXPORT_FIELDS})
        return buf.getvalue()

    def exceptions_as_json(
        self,
        *,
        status: str | None = None,
        category: str | None = None,
    ) -> list[dict[str, Any]]:
        return self.recon_repo.list_exceptions(status=status, category=category)
