"""Invoice CRUD, pagination, filtering, and CSV/JSON batch upload endpoints."""
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile

from app.core.security import require_role
from app.models.invoice import InvoiceIn, InvoiceOut, InvoicePage, InvoiceStatus, InvoiceUpdate
from app.models.pipeline import IngestJobOut

router = APIRouter(prefix="/invoices", tags=["invoices"])
VIEWER = [Depends(require_role("viewer"))]
CLERK = require_role("clerk")


@router.get("", response_model=InvoicePage, dependencies=VIEWER)
def list_invoices(
    request: Request,
    status: InvoiceStatus | None = None,
    vendor: str | None = None,
    search: str | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> InvoicePage:
    """Return a filtered, paginated page of invoices."""
    items, total = request.app.state.invoice_repo.list_page(
        status=status,
        vendor=vendor,
        search=search,
        due_from=due_from,
        due_to=due_to,
        limit=limit,
        offset=offset,
    )
    next_offset = offset + limit if offset + limit < total else None
    return InvoicePage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        next_offset=next_offset,
    )


@router.get("/{invoice_id}", response_model=InvoiceOut, dependencies=VIEWER)
def get_invoice(invoice_id: str, request: Request) -> dict[str, Any]:
    """Return one invoice by ID."""
    row = request.app.state.invoice_repo.get(invoice_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{invoice_id} not found")
    return row


@router.post("", response_model=InvoiceOut, status_code=201)
def create_invoice(
    body: InvoiceIn,
    request: Request,
    response: Response,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Create a single invoice (clerk+)."""
    try:
        created = request.app.state.invoice_repo.create(body.model_dump())
    except KeyError:
        raise HTTPException(status_code=409, detail=f"{body.invoice_id} already exists") from None

    request.app.state.audit_repo.log(
        user_id=actor["user_id"],
        action="create_invoice",
        entity_type="invoice",
        entity_id=body.invoice_id,
        summary=f"Created invoice {body.invoice_id} ({body.vendor}, {body.amount})",
    )
    response.headers["Location"] = f"/api/v1/invoices/{body.invoice_id}"
    return created


@router.patch("/{invoice_id}", response_model=InvoiceOut)
def update_invoice(
    invoice_id: str,
    body: InvoiceUpdate,
    request: Request,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Partially update invoice status, amount, or notes (clerk+)."""
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(status_code=400, detail="Nothing to change")
    updated = request.app.state.invoice_repo.update(invoice_id, changes)
    if updated is None:
        raise HTTPException(status_code=404, detail=f"{invoice_id} not found")

    request.app.state.audit_repo.log(
        user_id=actor["user_id"],
        action="update_invoice",
        entity_type="invoice",
        entity_id=invoice_id,
        summary=f"Updated invoice {invoice_id}: {', '.join(changes.keys())}",
    )
    return updated


@router.post("/upload", response_model=IngestJobOut)
async def upload_invoices(
    request: Request,
    file: UploadFile = File(...),
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Upload a CSV or JSON invoice batch through cleaning, contracts, and quarantine."""
    content = await file.read()
    return request.app.state.ingestion_service.ingest_invoices(
        filename=file.filename or "invoices.csv",
        content=content,
        actor_user_id=actor["user_id"],
    )
