"""Pydantic schemas for invoice CRUD, pagination, and filtering."""
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

InvoiceStatus = Literal["open", "matched", "exception"]


class InvoiceIn(BaseModel):
    """Payload to create a single invoice."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    invoice_id: str = Field(pattern=r"^INV-\d{3,6}$", examples=["INV-031"])
    vendor: str = Field(min_length=1, max_length=100)
    amount: float = Field(ge=0, allow_inf_nan=False)
    due_date: date
    status: InvoiceStatus = "open"
    notes: str | None = Field(default=None, max_length=2000)


class InvoiceUpdate(BaseModel):
    """Payload to partially update an invoice."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: InvoiceStatus | None = None
    amount: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    notes: str | None = Field(default=None, max_length=2000)


class InvoiceOut(BaseModel):
    """Invoice returned by the API."""

    invoice_id: str
    vendor_id: int
    vendor: str
    amount: float
    due_date: date
    status: InvoiceStatus
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class InvoicePage(BaseModel):
    """Paginated invoice listing."""

    items: list[InvoiceOut]
    total: int
    limit: int
    offset: int
    next_offset: int | None
