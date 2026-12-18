"""Liveness and database readiness endpoints."""
from fastapi import APIRouter, HTTPException, Request

from app.core.database import check_database

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@router.get("/ready")
def ready(request: Request) -> dict[str, str]:
    """Readiness probe verifying database connectivity."""
    try:
        check_database(request.app.state.engine)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Database unavailable: {exc}") from exc
    return {"status": "ready", "database": "ok"}
