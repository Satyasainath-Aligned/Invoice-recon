"""Pydantic schemas for human-in-the-loop agent proposals."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ProposalType = Literal["resolve_exception", "manual_match", "vendor_followup"]
ProposalStatus = Literal["pending", "approved", "rejected"]
TargetEntityType = Literal["exception", "invoice", "vendor"]

# The entity each proposal type acts on. The target type is derived from the proposal type, never trusted.
TARGET_TYPE_FOR: dict[str, str] = {
    "resolve_exception": "exception",
    "manual_match": "invoice",
    "vendor_followup": "vendor",
}


class ResolveExceptionPayload(BaseModel):
    """What approving a `resolve_exception` proposal will do (via the exception triage service)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    status: Literal["under_review", "resolved", "dismissed"] = "resolved"
    resolution_note: str | None = Field(default=None, max_length=1000)
    mark_invoice_matched: bool = False


class ManualMatchPayload(BaseModel):
    """What approving a `manual_match` proposal will do. The invoice is the proposal target."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    payment_id: str = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=500)


class VendorFollowupPayload(BaseModel):
    """A drafted vendor message. Approving records the decision only; nothing is ever sent from here."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=4000)
    channel: Literal["email", "phone", "portal"] = "email"


PAYLOAD_MODELS: dict[str, type[BaseModel]] = {
    "resolve_exception": ResolveExceptionPayload,
    "manual_match": ManualMatchPayload,
    "vendor_followup": VendorFollowupPayload,
}


class ProposalCreateIn(BaseModel):
    """An agent (or clerk) drafting an action. Always created as `pending`; never executed on creation."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    proposal_type: ProposalType
    target_entity_type: TargetEntityType | None = None
    target_entity_id: str = Field(min_length=1, max_length=50)
    payload: dict[str, Any] = Field(default_factory=dict)
    rationale: str = Field(min_length=5, max_length=2000)
    created_by_agent: str = Field(default="agent", min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_.:\- ]+$")


class ProposalReviewIn(BaseModel):
    """Optional reviewer note recorded in the audit log with the decision."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    note: str | None = Field(default=None, max_length=500)


class ProposalWarning(BaseModel):
    """Live check against the current ledger state. `blocking` warnings make approval impossible."""

    code: str
    message: str
    blocking: bool


class ProposalOut(BaseModel):
    proposal_id: int
    proposal_type: ProposalType
    status: ProposalStatus
    target_entity_type: str
    target_entity_id: str
    payload: dict[str, Any]
    rationale: str
    created_by_agent: str
    reviewed_by: int | None = None
    reviewed_by_username: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    # Computed per request for pending proposals (empty once reviewed):
    warnings: list[ProposalWarning] = Field(default_factory=list)
    can_approve: bool = True
    impact: str = ""
    # Only set on the response of create/approve:
    redacted_kinds: list[str] = Field(default_factory=list)
    outcome: str | None = None


class ProposalSummaryOut(BaseModel):
    pending: int
    approved: int
    rejected: int
    blocked_pending: int = 0
    oldest_pending_at: datetime | None = None
