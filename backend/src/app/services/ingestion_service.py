"""CSV/JSON ingestion pipeline with cleaning, contract checks, upserts, and quarantine."""
import csv
import io
import json
import uuid
from typing import Any

from fastapi import HTTPException

from app.repositories.audit_repo import AuditRepository
from app.repositories.invoice_repo import InvoiceRepository
from app.repositories.payment_repo import PaymentRepository
from app.repositories.vendor_repo import VendorRepository
from app.services.cleaning_service import clean_invoice_rows, clean_payment_rows
from app.services.contract_service import (
    InvoiceContractRow,
    PaymentContractRow,
    validate_invoice_batch,
    validate_payment_batch,
)


def parse_uploaded_records(filename: str, content: bytes) -> tuple[list[dict[str, Any]], set[str]]:
    """Decode uploaded CSV or JSON bytes into raw record dicts and header column names."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"File must be UTF-8 encoded: {exc}") from exc

    lower_name = (filename or "").lower()
    if lower_name.endswith(".json"):
        try:
            loaded = json.loads(text)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON file: {exc}") from exc
        if isinstance(loaded, dict) and isinstance(loaded.get("items"), list):
            loaded = loaded["items"]
        if not isinstance(loaded, list) or not all(isinstance(r, dict) for r in loaded):
            raise HTTPException(status_code=400, detail="JSON payload must be a list of objects")
        headers = set().union(*(r.keys() for r in loaded)) if loaded else set()
        return loaded, headers

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV file is empty or missing headers")
    headers = {h.strip() for h in reader.fieldnames if h}
    rows = [
        {(k.strip() if k else ""): v for k, v in row.items()}
        for row in reader
    ]
    return rows, headers


class IngestionService:
    """Orchestrates batch uploads and quarantine reprocessing."""

    def __init__(
        self,
        vendor_repo: VendorRepository,
        invoice_repo: InvoiceRepository,
        payment_repo: PaymentRepository,
        audit_repo: AuditRepository,
    ):
        self.vendor_repo = vendor_repo
        self.invoice_repo = invoice_repo
        self.payment_repo = payment_repo
        self.audit_repo = audit_repo

    def ingest_invoices(
        self,
        *,
        filename: str,
        content: bytes,
        actor_user_id: int | None,
    ) -> dict[str, Any]:
        raw_rows, headers = parse_uploaded_records(filename, content)
        cleaned = clean_invoice_rows(raw_rows)
        accepted, quarantined, table_errors = validate_invoice_batch(cleaned, headers=headers)
        batch_id = uuid.uuid4().hex[:12]

        if table_errors:
            raise HTTPException(status_code=422, detail="; ".join(table_errors))

        self.payment_repo.add_quarantine_many(
            source_type="invoice",
            batch_id=batch_id,
            bad_rows=quarantined,
        )
        upserted = self.invoice_repo.upsert_many(accepted)

        self.audit_repo.log(
            user_id=actor_user_id,
            action="ingest_invoices",
            entity_type="batch",
            entity_id=batch_id,
            summary=f"Uploaded {filename}: {upserted} upserted, {len(quarantined)} quarantined",
        )
        return {
            "batch_id": batch_id,
            "source_type": "invoice",
            "filename": filename,
            "total_rows": len(raw_rows),
            "cleaned_rows": len(cleaned),
            "accepted_rows": len(accepted),
            "quarantined_rows": len(quarantined),
            "upserted_rows": upserted,
            "table_errors": table_errors,
        }

    def ingest_payments(
        self,
        *,
        filename: str,
        content: bytes,
        actor_user_id: int | None,
    ) -> dict[str, Any]:
        raw_rows, headers = parse_uploaded_records(filename, content)
        cleaned = clean_payment_rows(raw_rows)
        accepted, quarantined, table_errors = validate_payment_batch(cleaned, headers=headers)
        batch_id = uuid.uuid4().hex[:12]

        if table_errors:
            raise HTTPException(status_code=422, detail="; ".join(table_errors))

        self.payment_repo.add_quarantine_many(
            source_type="payment",
            batch_id=batch_id,
            bad_rows=quarantined,
        )
        upserted = self.payment_repo.upsert_many(accepted, source_file=filename)

        self.audit_repo.log(
            user_id=actor_user_id,
            action="ingest_payments",
            entity_type="batch",
            entity_id=batch_id,
            summary=f"Uploaded {filename}: {upserted} upserted, {len(quarantined)} quarantined",
        )
        return {
            "batch_id": batch_id,
            "source_type": "payment",
            "filename": filename,
            "total_rows": len(raw_rows),
            "cleaned_rows": len(cleaned),
            "accepted_rows": len(accepted),
            "quarantined_rows": len(quarantined),
            "upserted_rows": upserted,
            "table_errors": table_errors,
        }

    def reprocess_quarantine(
        self,
        quarantine_id: int,
        payload: dict[str, Any],
        actor_user_id: int | None,
    ) -> dict[str, Any]:
        record = self.payment_repo.get_quarantine(quarantine_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Quarantine record {quarantine_id} not found")
        if record["status"] != "pending":
            raise HTTPException(status_code=409, detail=f"Quarantine record {quarantine_id} is already {record['status']}")

        source_type = record["source_type"]
        if source_type == "invoice":
            cleaned = clean_invoice_rows([payload])[0]
            try:
                validated = InvoiceContractRow.model_validate(cleaned).model_dump()
            except Exception as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            self.invoice_repo.upsert_many([validated])
        else:
            cleaned = clean_payment_rows([payload])[0]
            try:
                validated = PaymentContractRow.model_validate(cleaned).model_dump()
            except Exception as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            self.payment_repo.upsert_many([validated], source_file=f"quarantine:{quarantine_id}")

        updated = self.payment_repo.update_quarantine_status(
            quarantine_id,
            "reprocessed",
            raw_payload=payload,
        )
        self.audit_repo.log(
            user_id=actor_user_id,
            action="reprocess_quarantine",
            entity_type="quarantine",
            entity_id=str(quarantine_id),
            summary=f"Reprocessed {source_type} quarantine #{quarantine_id}",
        )
        assert updated is not None
        return updated

    def discard_quarantine(self, quarantine_id: int, actor_user_id: int | None) -> dict[str, Any]:
        record = self.payment_repo.get_quarantine(quarantine_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"Quarantine record {quarantine_id} not found")
        if record["status"] != "pending":
            raise HTTPException(status_code=409, detail=f"Quarantine record {quarantine_id} is already {record['status']}")

        updated = self.payment_repo.update_quarantine_status(quarantine_id, "discarded")
        self.audit_repo.log(
            user_id=actor_user_id,
            action="discard_quarantine",
            entity_type="quarantine",
            entity_id=str(quarantine_id),
            summary=f"Discarded {record['source_type']} quarantine #{quarantine_id}",
        )
        assert updated is not None
        return updated

    def status_summary(self) -> dict[str, Any]:
        q_counts = self.payment_repo.quarantine_counts()
        return {
            "vendors_count": self.vendor_repo.count(),
            "invoices_count": self.invoice_repo.count(),
            "payments_count": self.payment_repo.count(),
            "quarantine_pending": q_counts["pending"],
            "quarantine_reprocessed": q_counts["reprocessed"],
            "quarantine_discarded": q_counts["discarded"],
        }
