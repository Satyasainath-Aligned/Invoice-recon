"""Pydantic schemas for ingestion jobs, quarantine records, and pipeline status."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SourceType = Literal["invoice", "payment"]
QuarantineStatus = Literal["pending", "reprocessed", "discarded"]


class IngestJobOut(BaseModel):
    """Summary returned after uploading and processing a CSV/JSON batch."""

    batch_id: str
    source_type: SourceType
    filename: str
    total_rows: int
    cleaned_rows: int
    accepted_rows: int
    quarantined_rows: int
    upserted_rows: int
    table_errors: list[str] = Field(default_factory=list)


class QuarantineOut(BaseModel):
    """One quarantined source row with validation error details."""

    quarantine_id: int
    source_type: SourceType
    batch_id: str
    raw_payload: dict[str, Any]
    errors: str
    status: QuarantineStatus
    created_at: datetime


class ReprocessIn(BaseModel):
    """Corrected payload submitted by a clerk to re-validate and load a quarantined row."""

    model_config = ConfigDict(extra="forbid")
    payload: dict[str, Any]


class PipelineStatusOut(BaseModel):
    """Current record and quarantine counts across the pipeline."""

    vendors_count: int
    invoices_count: int
    payments_count: int
    quarantine_pending: int
    quarantine_reprocessed: int
    quarantine_discarded: int
