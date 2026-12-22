"""Pydantic schemas for invoice CRUD, pagination, and filtering."""
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

InvoiceStatus = Literal["open", "matched", "exception"]


class InvoiceIn(BaseModel):
    """Payload to create a single invoice."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    invoice_id: str = Field(pattern=r"^INV-\d{3,10}$", examples=["INV-031"])
    vendor: str = Field(min_length=1, max_length=100)
    amount: float = Field(ge=0, allow_inf_nan=False)
    due_date: date
    status: InvoiceStatus = "open"
    notes: str | None = Field(default=None, max_length=2000)
    received_on: date | None = None
    po_number: str | None = Field(default=None, max_length=50)
    has_po: bool | None = None
    line_count: int | None = Field(default=None, ge=1)
    origin: str | None = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="before")
    @classmethod
    def derive_has_po(cls, value: Any) -> Any:
        if isinstance(value, dict):
            value = dict(value)
            if value.get("has_po") is None and value.get("po_number") is not None:
                value["has_po"] = bool(str(value["po_number"]).strip())
        return value


class InvoiceUpdate(BaseModel):
    """Payload to partially update an invoice."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: InvoiceStatus | None = None
    amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    notes: str | None = Field(default=None, max_length=2000)
    received_on: date | None = None
    po_number: str | None = Field(default=None, max_length=50)
    has_po: bool | None = None
    line_count: int | None = Field(default=None, ge=1)
    origin: str | None = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="before")
    @classmethod
    def derive_has_po(cls, value: Any) -> Any:
        if isinstance(value, dict):
            value = dict(value)
            if "po_number" in value and value.get("has_po") is None:
                value["has_po"] = bool(str(value["po_number"] or "").strip())
        return value


class InvoiceOut(BaseModel):
    """Invoice returned by the API."""

    invoice_id: str
    vendor_id: int
    vendor: str
    amount: float
    due_date: date
    status: InvoiceStatus
    notes: str | None = None
    received_on: date | None = None
    po_number: str | None = None
    has_po: bool | None = None
    line_count: int | None = None
    origin: str | None = None
    created_at: datetime
    updated_at: datetime


class InvoicePage(BaseModel):
    """Paginated invoice listing."""

    items: list[InvoiceOut]
    total: int
    limit: int
    offset: int
    next_offset: int | None
