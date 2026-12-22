"""Pydantic models for vendors."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class VendorOut(BaseModel):
    vendor_id: int
    name: str
    do_not_contact: bool = False
    created_at: datetime


class VendorSummary(BaseModel):
    vendor_id: int
    name: str
    do_not_contact: bool = False
    invoice_count: int
    total_amount: float
    open_count: int
    matched_count: int
    exception_count: int


class VendorUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    do_not_contact: bool
