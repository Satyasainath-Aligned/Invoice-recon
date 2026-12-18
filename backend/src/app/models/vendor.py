"""Pydantic models for vendors."""
from datetime import datetime

from pydantic import BaseModel


class VendorOut(BaseModel):
    vendor_id: int
    name: str
    created_at: datetime


class VendorSummary(BaseModel):
    vendor_id: int
    name: str
    invoice_count: int
    total_amount: float
    open_count: int
    matched_count: int
    exception_count: int
