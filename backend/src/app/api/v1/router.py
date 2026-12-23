"""Version 1 API router aggregation."""
from fastapi import APIRouter

from app.api.v1.assistant import router as assistant_router
from app.api.v1.auth import router as auth_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.exceptions import router as exceptions_router
from app.api.v1.invoices import router as invoices_router
from app.api.v1.payments import router as payments_router
from app.api.v1.pipeline import router as pipeline_router
from app.api.v1.reconciliation import router as reconciliation_router
from app.api.v1.scoring import router as scoring_router
from app.api.v1.sync import router as sync_router
from app.api.v1.vendors import router as vendors_router
from app.api.v1.briefing import router as briefing_router
from app.api.v1.proposals import router as proposals_router
from app.api.v1.rag import router as rag_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth_router)
api_router.include_router(vendors_router)
api_router.include_router(scoring_router)
api_router.include_router(invoices_router)
api_router.include_router(payments_router)
api_router.include_router(pipeline_router)
api_router.include_router(reconciliation_router)
api_router.include_router(exceptions_router)
api_router.include_router(dashboard_router)
api_router.include_router(assistant_router)
api_router.include_router(sync_router)
api_router.include_router(briefing_router)
api_router.include_router(proposals_router)
api_router.include_router(rag_router)