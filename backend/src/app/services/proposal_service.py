"""Human-in-the-loop agent proposals: agents draft, a clerk/admin approves, only then does anything execute.

Safety rules enforced here (never delegated to an LLM):
- Creating a proposal never touches the ledger; approval runs the existing deterministic services.
- PII is redacted from the rationale and every string in the payload before anything is stored.
- Vendors flagged `do_not_contact` can never receive a follow-up draft (checked on create AND on approve).
- Every approval/rejection is audit-logged, with the reviewer's note.
- Approval is claim-first: a compare-and-set flips `pending -> approved` for exactly one reviewer, so a double
  click or two clerks cannot execute the same action twice. If execution fails the claim is released.
- Live checks re-read the ledger, so a proposal that went stale (exception already closed, payment linked
  elsewhere, vendor now do-not-contact) cannot be approved.
"""
from __future__ import annotations

import json
from typing import Any

from fastapi import HTTPException
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.core.ml_bridge import ensure_ml_on_path
from app.models.proposal import (
    PAYLOAD_MODELS,
    TARGET_TYPE_FOR,
    ProposalCreateIn,
    ProposalWarning,
)
from app.models.reconciliation import ExceptionUpdateIn
from app.repositories.audit_repo import AuditRepository
from app.repositories.invoice_repo import InvoiceRepository
from app.repositories.payment_repo import PaymentRepository
from app.repositories.proposal_repo import DuplicatePendingProposal, ProposalRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.vendor_repo import VendorRepository
from app.services.exception_service import ExceptionService
from app.services.reconciliation_service import ReconciliationService

ensure_ml_on_path()
from recon_ml.llm.guardrails import redact_pii  # noqa: E402

MAX_PAYLOAD_BYTES = 8_000
MAX_JSON_DEPTH = 5
AMOUNT_CAUTION = 0.50  # same default tolerance the reconciliation engine uses


def _invalid(field: str, problem: str) -> RequestValidationError:
    """422 in the standard `validation_error` envelope."""
    return RequestValidationError([{"loc": ("body", field), "msg": problem, "type": "value_error"}])


def _redact_value(value: Any, kinds: set[str], depth: int = 0) -> Any:
    """Recursively redact PII from every string in a JSON-like value."""
    if depth > MAX_JSON_DEPTH:
        raise _invalid("payload", f"payload is nested deeper than {MAX_JSON_DEPTH} levels")
    if isinstance(value, str):
        clean, found = redact_pii(value)
        kinds.update(found)
        return clean
    if isinstance(value, dict):
        return {str(k): _redact_value(v, kinds, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_value(v, kinds, depth + 1) for v in value]
    return value


class _LedgerView:
    """Per-request cache so evaluating many proposals reads the match table once."""

    def __init__(self, recon_repo: ReconciliationRepository):
        self._recon_repo = recon_repo
        self._matches: list[dict[str, Any]] | None = None

    @property
    def matches(self) -> list[dict[str, Any]]:
        if self._matches is None:
            self._matches = self._recon_repo.list_matches()
        return self._matches


class ProposalService:
    """Draft / review / execute workflow for AI-suggested actions."""

    def __init__(
        self,
        *,
        proposal_repo: ProposalRepository,
        recon_repo: ReconciliationRepository,
        vendor_repo: VendorRepository,
        invoice_repo: InvoiceRepository,
        payment_repo: PaymentRepository,
        audit_repo: AuditRepository,
        exception_service: ExceptionService,
        reconciliation_service: ReconciliationService,
    ):
        self.proposal_repo = proposal_repo
        self.recon_repo = recon_repo
        self.vendor_repo = vendor_repo
        self.invoice_repo = invoice_repo
        self.payment_repo = payment_repo
        self.audit_repo = audit_repo
        self.exception_service = exception_service
        self.reconciliation_service = reconciliation_service

    # ------------------------------------------------------------------ live checks

    def _live_checks(self, proposal: dict[str, Any], view: _LedgerView) -> list[ProposalWarning]:
        """Compare a proposal with the CURRENT ledger. Blocking warnings make approval impossible."""
        ptype = proposal["proposal_type"]
        target = str(proposal["target_entity_id"])
        payload = proposal["payload"]
        out: list[ProposalWarning] = []

        if ptype == "resolve_exception":
            exc = self.recon_repo.get_exception(int(target)) if target.isdigit() else None
            if exc is None:
                out.append(ProposalWarning(code="target_missing", message=f"Exception #{target} no longer exists.", blocking=True))
            elif exc["status"] in ("resolved", "dismissed"):
                out.append(
                    ProposalWarning(
                        code="already_closed",
                        message=f"Exception #{target} was already {exc['status']} by someone else.",
                        blocking=True,
                    )
                )
            elif payload.get("mark_invoice_matched") and exc["category"] == "value_mismatch":
                out.append(
                    ProposalWarning(
                        code="forces_match_over_mismatch",
                        message="This marks the invoice as matched even though the paid amount differs from the invoice. "
                        "Make sure the difference is understood.",
                        blocking=False,
                    )
                )
        elif ptype == "manual_match":
            payment_id = str(payload.get("payment_id", ""))
            invoice = self.invoice_repo.get(target)
            payment = self.payment_repo.get(payment_id)
            if invoice is None:
                out.append(ProposalWarning(code="target_missing", message=f"Invoice {target} no longer exists.", blocking=True))
            if payment is None:
                out.append(ProposalWarning(code="payment_missing", message=f"Payment {payment_id} no longer exists.", blocking=True))
            if invoice is not None and payment is not None:
                for m in view.matches:
                    if m["payment_id"] == payment_id and m["invoice_id"] != target:
                        out.append(
                            ProposalWarning(
                                code="payment_linked_elsewhere",
                                message=f"Payment {payment_id} is already linked to {m['invoice_id']}.",
                                blocking=True,
                            )
                        )
                        break
                for m in view.matches:
                    if m["invoice_id"] == target and m["payment_id"] != payment_id:
                        out.append(
                            ProposalWarning(
                                code="invoice_already_settled",
                                message=f"Invoice {target} is already settled by payment {m['payment_id']}.",
                                blocking=True,
                            )
                        )
                        break
                diff = round(float(payment["amount_paid"]) - float(invoice["amount"]), 2)
                if abs(diff) > AMOUNT_CAUTION:
                    out.append(
                        ProposalWarning(
                            code="amount_differs",
                            message=f"Invoiced {invoice['amount']:.2f} vs paid {payment['amount_paid']:.2f} "
                            f"(difference {diff:+.2f}). A manual match records the smaller amount.",
                            blocking=False,
                        )
                    )
        elif ptype == "vendor_followup":
            vendor = self.vendor_repo.get_summary(int(target)) if target.isdigit() else None
            if vendor is None:
                out.append(ProposalWarning(code="target_missing", message=f"Vendor {target} no longer exists.", blocking=True))
            elif vendor["do_not_contact"]:
                out.append(
                    ProposalWarning(
                        code="do_not_contact",
                        message=f"Vendor '{vendor['name']}' is flagged Do Not Contact. Follow-ups are blocked.",
                        blocking=True,
                    )
                )
        return out

    @staticmethod
    def _impact(proposal: dict[str, Any]) -> str:
        """Plain-language statement of exactly what approval will do."""
        ptype, target, p = proposal["proposal_type"], proposal["target_entity_id"], proposal["payload"]
        if ptype == "resolve_exception":
            extra = " and mark its invoice matched" if p.get("mark_invoice_matched") else ""
            return f"Sets exception #{target} to '{p.get('status', 'resolved')}'{extra}, then re-syncs invoice statuses."
        if ptype == "manual_match":
            return f"Links invoice {target} to payment {p.get('payment_id')} as a manual match and closes related exceptions."
        return "Records your approval of this vendor message in the audit log. Nothing is sent from ReconFlow."

    def _decorate(self, proposal: dict[str, Any], view: _LedgerView) -> dict[str, Any]:
        out = dict(proposal)
        out["impact"] = self._impact(proposal)
        if proposal["status"] == "pending":
            warnings = self._live_checks(proposal, view)
            out["warnings"] = [w.model_dump() for w in warnings]
            out["can_approve"] = not any(w.blocking for w in warnings)
        else:
            out["warnings"] = []
            out["can_approve"] = False
        return out

    # ------------------------------------------------------------------ queries

    def list_proposals(self, *, status: str | None, proposal_type: str | None, limit: int) -> list[dict[str, Any]]:
        view = _LedgerView(self.recon_repo)
        rows = self.proposal_repo.list(status=status, proposal_type=proposal_type, limit=limit)
        return [self._decorate(r, view) for r in rows]

    def get_proposal(self, proposal_id: int) -> dict[str, Any]:
        return self._decorate(self._require(proposal_id), _LedgerView(self.recon_repo))

    def summary(self) -> dict[str, Any]:
        counts = self.proposal_repo.counts()
        view = _LedgerView(self.recon_repo)
        pending = self.proposal_repo.list(status="pending", limit=500)
        blocked = sum(1 for p in pending if any(w.blocking for w in self._live_checks(p, view)))
        oldest = min((p["created_at"] for p in pending), default=None)
        return {**counts, "blocked_pending": blocked, "oldest_pending_at": oldest}

    def _require(self, proposal_id: int) -> dict[str, Any]:
        row = self.proposal_repo.get(proposal_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Proposal {proposal_id} not found")
        return row

    # ------------------------------------------------------------------ create

    def create(self, body: ProposalCreateIn, *, actor_user_id: int | None) -> dict[str, Any]:
        expected_target = TARGET_TYPE_FOR[body.proposal_type]
        if body.target_entity_type is not None and body.target_entity_type != expected_target:
            raise _invalid(
                "target_entity_type",
                f"a {body.proposal_type} proposal must target a {expected_target}, not a {body.target_entity_type}",
            )
        if expected_target in ("exception", "vendor") and not body.target_entity_id.isdigit():
            raise _invalid("target_entity_id", f"{expected_target} ids are numeric")

        try:
            model: BaseModel = PAYLOAD_MODELS[body.proposal_type].model_validate(body.payload)
        except ValidationError as exc:
            first = exc.errors()[0]
            loc = ".".join(str(p) for p in first["loc"]) or "payload"
            raise _invalid(f"payload.{loc}", first["msg"]) from None
        payload = model.model_dump()
        if body.proposal_type == "manual_match":
            payload["payment_id"] = payload["payment_id"].upper()
        if len(json.dumps(payload).encode()) > MAX_PAYLOAD_BYTES:
            raise _invalid("payload", f"payload is larger than {MAX_PAYLOAD_BYTES} bytes")

        target_id = body.target_entity_id.upper() if expected_target == "invoice" else body.target_entity_id

        # Refuse drafts that could never be approved, with the right status code.
        draft = {
            "proposal_type": body.proposal_type,
            "target_entity_type": expected_target,
            "target_entity_id": target_id,
            "payload": payload,
        }
        for warning in self._live_checks(draft, _LedgerView(self.recon_repo)):
            if not warning.blocking:
                continue
            status = 404 if warning.code in ("target_missing", "payment_missing") else 409
            raise HTTPException(status_code=status, detail=warning.message)

        kinds: set[str] = set()
        clean_rationale = _redact_value(body.rationale, kinds)
        clean_payload = _redact_value(payload, kinds)
        # Redaction must not break the typed payload (e.g. a placeholder inside an id field).
        try:
            PAYLOAD_MODELS[body.proposal_type].model_validate(clean_payload)
        except ValidationError:
            raise _invalid("payload", "payload became invalid after personal data was redacted") from None

        try:
            created = self.proposal_repo.create(
                proposal_type=body.proposal_type,
                target_entity_type=expected_target,
                target_entity_id=target_id,
                payload=clean_payload,
                rationale=clean_rationale,
                created_by_agent=body.created_by_agent,
            )
        except DuplicatePendingProposal as dup:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"A pending {body.proposal_type} proposal already exists for {expected_target} {target_id} "
                    f"(#{dup.existing_id}). Approve or reject it first."
                ),
            ) from None

        self.audit_repo.log(
            user_id=actor_user_id,
            action="proposal_created",
            entity_type="agent_proposal",
            entity_id=str(created["proposal_id"]),
            summary=(
                f"{body.created_by_agent} drafted {body.proposal_type} for {expected_target} {target_id}"
                + (f" (redacted: {', '.join(sorted(kinds))})" if kinds else "")
            ),
        )
        result = self._decorate(created, _LedgerView(self.recon_repo))
        result["redacted_kinds"] = sorted(kinds)
        return result

    # ------------------------------------------------------------------ review

    def _clean_note(self, note: str | None) -> str | None:
        if not note:
            return None
        clean, _ = redact_pii(note)
        return clean

    def approve(self, proposal_id: int, *, note: str | None, actor_user_id: int | None) -> dict[str, Any]:
        proposal = self._require(proposal_id)
        if proposal["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"Proposal #{proposal_id} was already {proposal['status']}; it cannot be approved again.",
            )
        blocking = [w for w in self._live_checks(proposal, _LedgerView(self.recon_repo)) if w.blocking]
        if blocking:
            raise HTTPException(status_code=409, detail=" ".join(w.message for w in blocking))

        # Claim first (compare-and-set). Only one reviewer can ever win this for a given proposal.
        if not self.proposal_repo.review(proposal_id, new_status="approved", reviewer_id=actor_user_id):
            raise HTTPException(
                status_code=409,
                detail=f"Proposal #{proposal_id} was just reviewed by someone else; refresh to see the result.",
            )
        clean_note = self._clean_note(note)
        try:
            outcome = self._execute(proposal, actor_user_id=actor_user_id, note=clean_note)
        except Exception as exc:
            self.proposal_repo.release_review(proposal_id, reviewer_id=actor_user_id)
            self.audit_repo.log(
                user_id=actor_user_id,
                action="proposal_approval_failed",
                entity_type="agent_proposal",
                entity_id=str(proposal_id),
                summary=f"Approval of {proposal['proposal_type']} failed and was rolled back to pending: {str(exc)[:200]}",
            )
            if isinstance(exc, HTTPException):
                raise
            if isinstance(exc, LookupError):
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            raise

        self.audit_repo.log(
            user_id=actor_user_id,
            action="proposal_approved",
            entity_type="agent_proposal",
            entity_id=str(proposal_id),
            summary=(
                f"Approved {proposal['proposal_type']} from {proposal['created_by_agent']} on "
                f"{proposal['target_entity_type']} {proposal['target_entity_id']}: {outcome}"
                + (f" | Reviewer note: {clean_note}" if clean_note else "")
            ),
        )
        result = self._decorate(self._require(proposal_id), _LedgerView(self.recon_repo))
        result["outcome"] = outcome
        return result

    def reject(self, proposal_id: int, *, note: str | None, actor_user_id: int | None) -> dict[str, Any]:
        proposal = self._require(proposal_id)
        if proposal["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"Proposal #{proposal_id} was already {proposal['status']}; it cannot be rejected.",
            )
        if not self.proposal_repo.review(proposal_id, new_status="rejected", reviewer_id=actor_user_id):
            raise HTTPException(
                status_code=409,
                detail=f"Proposal #{proposal_id} was just reviewed by someone else; refresh to see the result.",
            )
        clean_note = self._clean_note(note)
        self.audit_repo.log(
            user_id=actor_user_id,
            action="proposal_rejected",
            entity_type="agent_proposal",
            entity_id=str(proposal_id),
            summary=(
                f"Rejected {proposal['proposal_type']} from {proposal['created_by_agent']} on "
                f"{proposal['target_entity_type']} {proposal['target_entity_id']}; nothing was changed"
                + (f" | Reviewer note: {clean_note}" if clean_note else "")
            ),
        )
        result = self._decorate(self._require(proposal_id), _LedgerView(self.recon_repo))
        result["outcome"] = "Rejected. The ledger was not changed."
        return result

    # ------------------------------------------------------------------ execution (deterministic services only)

    def _execute(self, proposal: dict[str, Any], *, actor_user_id: int | None, note: str | None) -> str:
        ptype = proposal["proposal_type"]
        target = str(proposal["target_entity_id"])
        # Re-validate the stored payload so a tampered row can never reach the services.
        payload = PAYLOAD_MODELS[ptype].model_validate(proposal["payload"]).model_dump()
        pid = proposal["proposal_id"]

        if ptype == "resolve_exception":
            resolution = payload.get("resolution_note") or f"Approved agent proposal #{pid}"
            self.exception_service.update_exception(
                int(target),
                ExceptionUpdateIn(
                    status=payload["status"],
                    resolution_note=resolution[:1000],
                    mark_invoice_matched=payload["mark_invoice_matched"],
                ),
                actor_user_id,
            )
            return f"Exception #{target} set to {payload['status']}."
        if ptype == "manual_match":
            self.reconciliation_service.manual_match(
                invoice_id=target,
                payment_id=payload["payment_id"],
                note=(payload.get("note") or f"Approved agent proposal #{pid}")[:500],
                actor_user_id=actor_user_id,
            )
            return f"Linked {target} to {payload['payment_id']} as a manual match."
        return "Vendor follow-up approved. Nothing was sent; use the approved draft in your own mail client."
