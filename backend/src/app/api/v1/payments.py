"""Bank payments ledger and statement upload endpoints."""
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile

from app.core.security import require_role
from app.models.payment import PaymentIn, PaymentOut, PaymentPage
from app.models.pipeline import IngestJobOut

router = APIRouter(prefix="/payments", tags=["payments"])
VIEWER = [Depends(require_role("viewer"))]
CLERK = require_role("clerk")


@router.get("", response_model=PaymentPage, dependencies=VIEWER)
def list_payments(
    request: Request,
    search: str | None = None,
    paid_from: date | None = None,
    paid_to: date | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> PaymentPage:
    """Return a filtered, paginated page of bank payments."""
    items, total = request.app.state.payment_repo.list_page(
        search=search,
        paid_from=paid_from,
        paid_to=paid_to,
        limit=limit,
        offset=offset,
    )
    next_offset = offset + limit if offset + limit < total else None
    return PaymentPage(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        next_offset=next_offset,
    )


@router.get("/{payment_id}", response_model=PaymentOut, dependencies=VIEWER)
def get_payment(payment_id: str, request: Request) -> dict[str, Any]:
    """Return one bank payment by ID."""
    row = request.app.state.payment_repo.get(payment_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{payment_id} not found")
    return row


@router.post("", response_model=PaymentOut, status_code=201)
def create_payment(
    body: PaymentIn,
    request: Request,
    response: Response,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Record a single bank payment (clerk+)."""
    try:
        created = request.app.state.payment_repo.create(body.model_dump())
    except KeyError:
        raise HTTPException(status_code=409, detail=f"{body.payment_id} already exists") from None

    request.app.state.audit_repo.log(
        user_id=actor["user_id"],
        action="create_payment",
        entity_type="payment",
        entity_id=body.payment_id,
        summary=f"Recorded payment {body.payment_id} for {body.invoice_ref} ({body.amount_paid})",
    )
    response.headers["Location"] = f"/api/v1/payments/{body.payment_id}"
    return created


@router.post("/upload", response_model=IngestJobOut)
async def upload_payments(
    request: Request,
    file: UploadFile = File(...),
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Upload a CSV or JSON bank statement batch through cleaning, contracts, and quarantine."""
    content = await file.read()
    return request.app.state.ingestion_service.ingest_payments(
        filename=file.filename or "payments.csv",
        content=content,
        actor_user_id=actor["user_id"],
    )
