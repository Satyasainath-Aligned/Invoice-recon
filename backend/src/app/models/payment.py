"""Pydantic schemas for bank payments CRUD and pagination."""
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class PaymentIn(BaseModel):
    """Payload to create a single bank payment record."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    payment_id: str = Field(min_length=1, max_length=20, examples=["P-033"])
    invoice_ref: str = Field(min_length=1, max_length=50, examples=["INV-031"])
    payer_name: str = Field(min_length=1, max_length=100)
    amount_paid: float = Field(ge=0, allow_inf_nan=False)
    paid_on: date
    source_file: str | None = Field(default=None, max_length=255)


class PaymentOut(BaseModel):
    """Bank payment returned by the API."""

    payment_id: str
    invoice_ref: str
    payer_name: str
    amount_paid: float
    paid_on: date
    source_file: str | None = None
    created_at: datetime


class PaymentPage(BaseModel):
    """Paginated payment listing."""

    items: list[PaymentOut]
    total: int
    limit: int
    offset: int
    next_offset: int | None
