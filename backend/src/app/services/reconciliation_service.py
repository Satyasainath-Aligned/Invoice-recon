"""Core invoice-to-payment reconciliation matching engine."""
import re
from difflib import SequenceMatcher
from typing import Any

from fastapi import HTTPException

from app.repositories.audit_repo import AuditRepository
from app.repositories.reconciliation_repo import ReconciliationRepository

NAME_THRESHOLD = 0.8
COMPANY_SUFFIXES = {"ltd", "pvt", "private", "limited", "inc", "llp", "co"}


def normalise_name(name: str) -> str:
    """Lowercase, strip punctuation, and remove common corporate suffixes."""
    words = re.sub(r"[^a-z0-9 ]", " ", name.lower()).split()
    return " ".join(w for w in words if w not in COMPANY_SUFFIXES)


def name_similarity(a: str, b: str) -> float:
    """Similarity score from 0.0 to 1.0 between two party names."""
    return SequenceMatcher(None, normalise_name(a), normalise_name(b)).ratio()


class ReconciliationService:
    """Matches invoices against bank payments and flags reconciliation exceptions."""

    def __init__(self, recon_repo: ReconciliationRepository, audit_repo: AuditRepository):
        self.recon_repo = recon_repo
        self.audit_repo = audit_repo

    def run_reconciliation(
        self,
        *,
        actor_user_id: int | None,
        tolerance: float = 0.5,
    ) -> dict[str, Any]:
        """Run all 6 SQL + fuzzy matching checks and persist results idempotently."""
        manual_matches = self.recon_repo.get_manual_matches()
        manual_invoices = {m["invoice_id"] for m in manual_matches}
        manual_payments = {m["payment_id"] for m in manual_matches}

        exact_rows = self.recon_repo.run_sql_file("r1_matched.sql")
        normalised_rows = self.recon_repo.run_sql_file("r6_normalised_match.sql")
        unmatched_rows = self.recon_repo.run_sql_file("r2_unmatched_invoices.sql")
        orphan_rows = self.recon_repo.run_sql_file("r3_orphan_payments.sql")
        mismatch_rows = self.recon_repo.run_sql_file("r4_value_mismatch.sql", {"tolerance": tolerance})
        duplicate_rows = self.recon_repo.run_sql_file("r5_duplicate_payments.sql")

        normalised_invoice_ids = {r["invoice_id"] for r in normalised_rows}
        normalised_payment_ids = {r["payment_id"] for r in normalised_rows}

        auto_matches: list[dict[str, Any]] = []
        seen_pairs: set[tuple[str, str]] = {(m["invoice_id"], m["payment_id"]) for m in manual_matches}
        for row in exact_rows:
            pair = (row["invoice_id"], row["payment_id"])
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            auto_matches.append(
                {
                    "invoice_id": row["invoice_id"],
                    "payment_id": row["payment_id"],
                    "match_type": "exact",
                    "matched_amount": min(float(row["amount"]), float(row["amount_paid"])),
                    "confidence": 1.0,
                }
            )
        for row in normalised_rows:
            pair = (row["invoice_id"], row["payment_id"])
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            auto_matches.append(
                {
                    "invoice_id": row["invoice_id"],
                    "payment_id": row["payment_id"],
                    "match_type": "normalised",
                    "matched_amount": min(float(row["amount"]), float(row["amount_paid"])),
                    "confidence": 0.9,
                }
            )

        candidates: list[dict[str, Any]] = []

        # r2: Missing payments (skip invoices covered by normalised or manual matches)
        for row in unmatched_rows:
            inv_id = row["invoice_id"]
            if inv_id in normalised_invoice_ids or inv_id in manual_invoices:
                continue
            candidates.append(
                {
                    "category": "missing_payment",
                    "severity": "medium",
                    "invoice_id": inv_id,
                    "payment_id": None,
                    "detail": f"No bank payment recorded for {inv_id} (amount {row['amount']})",
                }
            )

        # r3: Orphan payments (skip payments covered by normalised or manual matches)
        for row in orphan_rows:
            pay_id = row["payment_id"]
            if pay_id in normalised_payment_ids or pay_id in manual_payments:
                continue
            candidates.append(
                {
                    "category": "unknown_reference",
                    "severity": "high",
                    "invoice_id": None,
                    "payment_id": pay_id,
                    "detail": f"Reference {row['invoice_ref']!r} matches no known invoice_id",
                }
            )

        # r6: Messy reference format
        for row in normalised_rows:
            candidates.append(
                {
                    "category": "reference_format",
                    "severity": "low",
                    "invoice_id": row["invoice_id"],
                    "payment_id": row["payment_id"],
                    "detail": f"Reference {row['invoice_ref']!r} normalised to {row['invoice_id']!r}",
                }
            )

        # r4: Value mismatches on exact matches (and normalised matches)
        for row in mismatch_rows:
            candidates.append(
                {
                    "category": "value_mismatch",
                    "severity": "high",
                    "invoice_id": row["invoice_id"],
                    "payment_id": row["payment_id"],
                    "detail": f"Paid {row['amount_paid']} vs invoiced {row['amount']} (diff {row['difference']})",
                }
            )
        for row in normalised_rows:
            diff = round(float(row["amount_paid"]) - float(row["amount"]), 2)
            if abs(diff) > tolerance:
                candidates.append(
                    {
                        "category": "value_mismatch",
                        "severity": "high",
                        "invoice_id": row["invoice_id"],
                        "payment_id": row["payment_id"],
                        "detail": f"Paid {row['amount_paid']} vs invoiced {row['amount']} (diff {diff})",
                    }
                )

        # r5: Duplicate payment references
        for row in duplicate_rows:
            candidates.append(
                {
                    "category": "duplicate",
                    "severity": "high",
                    "invoice_id": row["matched_invoice_id"],
                    "payment_id": row["second_id"],
                    "detail": f"Duplicate payment for {row['invoice_ref']}: also paid by {row['first_id']}",
                }
            )

        # Fuzzy vendor/payer name check across exact and normalised matches
        for row in exact_rows + normalised_rows:
            score = name_similarity(row["vendor_name"], row["payer_name"])
            if score < NAME_THRESHOLD:
                candidates.append(
                    {
                        "category": "name_mismatch",
                        "severity": "medium",
                        "invoice_id": row["invoice_id"],
                        "payment_id": row["payment_id"],
                        "detail": f"Payer {row['payer_name']!r} vs vendor {row['vendor_name']!r} (similarity {score:.2f})",
                    }
                )

        run_summary = self.recon_repo.persist_reconciliation_run(
            triggered_by=actor_user_id,
            auto_matches=auto_matches,
            candidate_exceptions=candidates,
        )
        self.audit_repo.log(
            user_id=actor_user_id,
            action="run_reconciliation",
            entity_type="reconciliation_run",
            entity_id=str(run_summary["run_id"]),
            summary=(
                f"Run #{run_summary['run_id']}: {run_summary['matched_count']} matched invoices, "
                f"{run_summary['exception_count']} active exceptions"
            ),
        )
        return run_summary

    def list_runs(self) -> list[dict[str, Any]]:
        return self.recon_repo.list_runs()

    def list_matches(self, match_type: str | None = None) -> list[dict[str, Any]]:
        return self.recon_repo.list_matches(match_type=match_type)

    def manual_match(
        self,
        *,
        invoice_id: str,
        payment_id: str,
        note: str | None,
        actor_user_id: int | None,
    ) -> dict[str, Any]:
        try:
            match = self.recon_repo.create_manual_match(
                invoice_id=invoice_id,
                payment_id=payment_id,
                note=note,
                actor_user_id=actor_user_id,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        self.audit_repo.log(
            user_id=actor_user_id,
            action="manual_match",
            entity_type="match",
            entity_id=f"{invoice_id}:{payment_id}",
            summary=note or f"Manually matched {invoice_id} to {payment_id}",
        )
        return match
