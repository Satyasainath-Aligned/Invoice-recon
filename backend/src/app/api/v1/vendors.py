"""Vendor directory, summary, and do-not-contact flag endpoints."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.core.security import require_role
from app.models.vendor import VendorSummary, VendorUpdate

router = APIRouter(prefix="/vendors", tags=["vendors"])
VIEWER = [Depends(require_role("viewer"))]


@router.get("", response_model=list[VendorSummary], dependencies=VIEWER)
def list_vendors(request: Request) -> list[dict[str, Any]]:
    """List all vendors with invoice counts, totals, status breakdowns, and do-not-contact status."""
    return request.app.state.vendor_repo.list_summaries()


@router.get("/{vendor_id}", response_model=VendorSummary, dependencies=VIEWER)
def get_vendor(vendor_id: int, request: Request) -> dict[str, Any]:
    """Retrieve a single vendor summary."""
    row = request.app.state.vendor_repo.get_summary(vendor_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")
    return row


@router.patch("/{vendor_id}", response_model=VendorSummary)
def update_vendor(
    vendor_id: int,
    body: VendorUpdate,
    request: Request,
    actor: dict[str, Any] = Depends(require_role("clerk")),
) -> dict[str, Any]:
    """Update a vendor's database-backed do_not_contact flag and record an immutable audit entry."""
    updated = request.app.state.vendor_repo.update_do_not_contact(vendor_id, body.do_not_contact)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Vendor {vendor_id} not found")
    request.app.state.audit_repo.log(
        user_id=actor["user_id"],
        action="vendor.do_not_contact.updated",
        entity_type="vendor",
        entity_id=str(vendor_id),
        summary=f"Set do_not_contact={body.do_not_contact} for vendor {updated['name']}",
    )
    return updated
