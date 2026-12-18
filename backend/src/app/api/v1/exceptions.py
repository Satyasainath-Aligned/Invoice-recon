"""Exception triage, resolution, and CSV/JSON export endpoints."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.core.security import require_role
from app.models.reconciliation import (
    ExceptionCategory,
    ExceptionOut,
    ExceptionSeverity,
    ExceptionStatus,
    ExceptionUpdateIn,
)

router = APIRouter(prefix="/exceptions", tags=["exceptions"])
VIEWER = [Depends(require_role("viewer"))]
CLERK = require_role("clerk")


@router.get("", response_model=list[ExceptionOut], dependencies=VIEWER)
def list_exceptions(
    request: Request,
    status: ExceptionStatus | None = None,
    category: ExceptionCategory | None = None,
    severity: ExceptionSeverity | None = None,
    search: str | None = None,
) -> list[dict[str, Any]]:
    """List flagged exceptions with optional status, category, severity, and text filters."""
    return request.app.state.exception_service.list_exceptions(
        status=status,
        category=category,
        severity=severity,
        search=search,
    )


@router.get("/export", dependencies=VIEWER)
def export_exceptions(
    request: Request,
    format: Literal["csv", "json"] = "csv",
    status: ExceptionStatus | None = None,
    category: ExceptionCategory | None = None,
):
    """Export filtered reconciliation exceptions as CSV or JSON."""
    if format == "json":
        return request.app.state.export_service.exceptions_as_json(
            status=status,
            category=category,
        )
    csv_body = request.app.state.export_service.exceptions_as_csv(
        status=status,
        category=category,
    )
    return Response(
        content=csv_body,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="exceptions.csv"'},
    )


@router.get("/{exception_id}", response_model=ExceptionOut, dependencies=VIEWER)
def get_exception(exception_id: int, request: Request) -> dict[str, Any]:
    """Retrieve a single exception by ID."""
    return request.app.state.exception_service.get_exception(exception_id)


@router.patch("/{exception_id}", response_model=ExceptionOut)
def update_exception(
    exception_id: int,
    body: ExceptionUpdateIn,
    request: Request,
    actor: dict[str, Any] = Depends(CLERK),
) -> dict[str, Any]:
    """Review, resolve, or dismiss a flagged exception (clerk+)."""
    return request.app.state.exception_service.update_exception(
        exception_id,
        body,
        actor["user_id"],
    )
