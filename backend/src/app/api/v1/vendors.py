"""Vendor directory and vendor-level summary endpoints."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.security import require_role
from app.models.vendor import VendorSummary

router = APIRouter(prefix="/vendors", tags=["vendors"])
VIEWER = [Depends(require_role("viewer"))]


@router.get("", response_model=list[VendorSummary], dependencies=VIEWER)
def list_vendors(request: Request) -> list[dict[str, Any]]:
    """List all vendors with invoice counts, totals, and status breakdowns."""
    return request.app.state.vendor_repo.list_summaries()


@router.get("/{vendor_id}", response_model=VendorSummary, dependencies=VIEWER)
def get_vendor(vendor_id: int, request: Request) -> dict[str, Any]:
    """Retrieve a single vendor summary."""
    row = request.app.state.vendor_repo.get_summary(vendor_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")
    return row
