"""Idempotent seed script for initial development users and sample module datasets."""
import sys
from pathlib import Path

from sqlalchemy.engine import Engine

from app.core.config import APP_ROOT
from app.core.database import get_engine
from app.core.security import hash_password
from app.repositories.audit_repo import AuditRepository
from app.repositories.invoice_repo import InvoiceRepository
from app.repositories.payment_repo import PaymentRepository
from app.repositories.user_repo import UserRepository
from app.repositories.vendor_repo import VendorRepository
from app.services.ingestion_service import IngestionService

DEFAULT_USERS = [
    ("admin", "admin@reconcile.local", "System Admin", "AdminPass123!", "admin"),
    ("clerk", "clerk@reconcile.local", "Finance Clerk", "ClerkPass123!", "clerk"),
    ("viewer", "viewer@reconcile.local", "Audit Viewer", "ViewerPass123!", "viewer"),
]


def seed_initial_users(engine: Engine | None = None) -> int:
    """Create default admin, clerk, and viewer accounts if missing. Returns number created."""
    repo = UserRepository(engine or get_engine())
    created = 0
    for username, email, full_name, password, role in DEFAULT_USERS:
        if repo.get_by_username(username) is not None:
            continue
        repo.create(
            username=username,
            email=email,
            full_name=full_name,
            password_hash=hash_password(password),
            role=role,
            is_active=True,
        )
        created += 1
    return created


def seed_sample_data(engine: Engine | None = None) -> dict[str, int]:
    """Load sample invoices and bank payments from backend/data/samples/ idempotently."""
    db_engine = engine or get_engine()
    samples_dir = Path(APP_ROOT) / "backend" / "data" / "samples"
    service = IngestionService(
        vendor_repo=VendorRepository(db_engine),
        invoice_repo=InvoiceRepository(db_engine),
        payment_repo=PaymentRepository(db_engine),
        audit_repo=AuditRepository(db_engine),
    )
    inv_res = service.ingest_invoices(
        filename="sample_invoices.csv",
        content=(samples_dir / "sample_invoices.csv").read_bytes(),
        actor_user_id=None,
    )
    pay_res = service.ingest_payments(
        filename="sample_bank_payments.csv",
        content=(samples_dir / "sample_bank_payments.csv").read_bytes(),
        actor_user_id=None,
    )
    return {
        "invoices_upserted": inv_res["upserted_rows"],
        "payments_upserted": pay_res["upserted_rows"],
    }


if __name__ == "__main__":
    users_count = seed_initial_users()
    print(f"Seeded {users_count} user(s).")
    if "--with-samples" in sys.argv:
        counts = seed_sample_data()
        print(f"Seeded sample data: {counts}")
