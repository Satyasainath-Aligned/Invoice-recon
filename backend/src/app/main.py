"""FastAPI application factory and entrypoint."""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.engine import Engine

from app.api.v1.health import router as health_router
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.exceptions import register_error_handlers
from app.core.ml_bridge import ensure_ml_on_path
from app.core import observability

ensure_ml_on_path()
from recon_ml.llm.chunking import DEFAULT_DOCS_DIR
from recon_ml.llm.search import Retriever
from app.repositories.assistant_repo import AssistantRepository
from app.repositories.audit_repo import AuditRepository
from app.repositories.invoice_repo import InvoiceRepository
from app.repositories.payment_repo import PaymentRepository
from app.repositories.proposal_repo import ProposalRepository
from app.repositories.rag_repo import RagRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.user_repo import UserRepository
from app.repositories.vendor_repo import VendorRepository
from app.services.auth_service import AuthService
from app.services.dashboard_service import DashboardService
from app.services.exception_service import ExceptionService
from app.services.export_service import ExportService
from app.services.ingestion_service import IngestionService
from app.services.nyc_open_data import NOTES_PREFIX
from app.services.proposal_service import ProposalService
from app.services.rag_index_service import RagIndexService
from app.services.reconciliation_service import ReconciliationService
from app.services.sync_scheduler import RealDataSyncService


def create_app(engine: Engine | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    db_engine = engine or get_engine()

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        fastapi_app.state.sync_service.start_scheduler()
        try:
            yield
        finally:
            fastapi_app.state.sync_service.stop_scheduler()

    app = FastAPI(
        title="Invoice & Payment Reconciliation API",
        version="1.0.0",
        description="API for invoice matching, bank payment ingestion, exception triage, and RBAC auth.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    user_repo = UserRepository(db_engine)
    vendor_repo = VendorRepository(db_engine)
    invoice_repo = InvoiceRepository(db_engine)
    payment_repo = PaymentRepository(db_engine)
    audit_repo = AuditRepository(db_engine)
    recon_repo = ReconciliationRepository(db_engine)
    assistant_repo = AssistantRepository(db_engine)
    proposal_repo = ProposalRepository(db_engine)

    app.state.engine = db_engine
    app.state.user_repo = user_repo
    app.state.vendor_repo = vendor_repo
    app.state.invoice_repo = invoice_repo
    app.state.payment_repo = payment_repo
    app.state.audit_repo = audit_repo
    app.state.recon_repo = recon_repo
    app.state.assistant_repo = assistant_repo
    app.state.proposal_repo = proposal_repo

    app.state.auth_service = AuthService(user_repo)
    app.state.ingestion_service = IngestionService(
        vendor_repo=vendor_repo,
        invoice_repo=invoice_repo,
        payment_repo=payment_repo,
        audit_repo=audit_repo,
    )
    app.state.reconciliation_service = ReconciliationService(
        recon_repo=recon_repo,
        audit_repo=audit_repo,
    )
    app.state.exception_service = ExceptionService(
        recon_repo=recon_repo,
        audit_repo=audit_repo,
    )
    app.state.dashboard_service = DashboardService(
        recon_repo=recon_repo,
        audit_repo=audit_repo,
    )
    app.state.export_service = ExportService(recon_repo=recon_repo)
    app.state.proposal_service = ProposalService(
        proposal_repo=proposal_repo,
        recon_repo=recon_repo,
        vendor_repo=vendor_repo,
        invoice_repo=invoice_repo,
        payment_repo=payment_repo,
        audit_repo=audit_repo,
        exception_service=app.state.exception_service,
        reconciliation_service=app.state.reconciliation_service,
    )
    app.state.rag_repo = RagRepository(db_engine)
    app.state.rag_service = RagIndexService(app.state.rag_repo)
    app.state.sync_service = RealDataSyncService(
        ingestion_service=app.state.ingestion_service,
        reconciliation_service=app.state.reconciliation_service,
        audit_repo=audit_repo,
        watermark_provider=lambda: invoice_repo.latest_due_date_for_notes_prefix(NOTES_PREFIX),
        # Each sync changes the data the assistant reasons about, so refresh its embedding index right after.
        on_synced=app.state.rag_service.sync,
    )
    app.state.retriever = Retriever(docs_dir=DEFAULT_DOCS_DIR)

    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router)
    observability.instrument(app)
    return app


app = create_app()
