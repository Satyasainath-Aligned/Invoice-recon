"""Row-level and batch-level data contracts adapted from Module 10."""
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

WINDOW_START = date(2026, 1, 1)
WINDOW_END = date(2028, 12, 31)
REQUIRED_INVOICE_COLUMNS = {"invoice_id", "vendor", "amount", "due_date"}
REQUIRED_PAYMENT_COLUMNS = {"payment_id", "invoice_ref", "payer_name", "amount_paid", "paid_on"}


class InvoiceContractRow(BaseModel):
    """Row-level data contract for ingested invoices."""

    model_config = ConfigDict(str_strip_whitespace=True)

    invoice_id: str = Field(pattern=r"^INV-\d{3,10}$")
    vendor: str = Field(min_length=1, max_length=100)
    amount: float = Field(ge=0, allow_inf_nan=False)
    due_date: date
    status: Literal["open", "matched", "exception"] = "open"
    notes: str | None = Field(default=None, max_length=2000)
    received_on: date | None = None
    po_number: str | None = Field(default=None, max_length=50)
    has_po: bool | None = None
    line_count: int | None = Field(default=None, ge=1)
    origin: str | None = Field(default=None, min_length=1, max_length=50)

    @model_validator(mode="before")
    @classmethod
    def derive_has_po(cls, value: Any) -> Any:
        if isinstance(value, dict):
            value = dict(value)
            if value.get("has_po") is None and value.get("po_number") is not None:
                value["has_po"] = bool(str(value["po_number"]).strip())
        return value

    @field_validator("due_date")
    @classmethod
    def inside_window(cls, value: date) -> date:
        if not WINDOW_START <= value <= WINDOW_END:
            raise ValueError(f"outside contract window {WINDOW_START} to {WINDOW_END}")
        return value


class PaymentContractRow(BaseModel):
    """Row-level data contract for ingested bank payments."""

    model_config = ConfigDict(str_strip_whitespace=True)

    payment_id: str = Field(min_length=1, max_length=20)
    invoice_ref: str = Field(min_length=1, max_length=50)
    payer_name: str = Field(min_length=1, max_length=100)
    amount_paid: float = Field(ge=0, allow_inf_nan=False)
    paid_on: date
    source_file: str | None = Field(default=None, max_length=255)


def _format_errors(exc: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}"
        for err in exc.errors()
    )


def validate_invoice_batch(
    rows: list[dict[str, Any]],
    headers: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Validate invoice rows; return (accepted, quarantined, table_errors)."""
    table_errors: list[str] = []
    if headers is not None:
        missing = sorted(REQUIRED_INVOICE_COLUMNS - headers)
        if missing:
            table_errors.append(f"Missing required columns: {', '.join(missing)}")
            return [], [], table_errors

    accepted: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for row in rows:
        try:
            validated = InvoiceContractRow.model_validate(row).model_dump()
        except ValidationError as exc:
            quarantined.append({"raw_payload": row, "errors": _format_errors(exc)})
            continue

        inv_id = validated["invoice_id"]
        if inv_id in seen_ids:
            quarantined.append(
                {
                    "raw_payload": row,
                    "errors": f"invoice_id: duplicate invoice_id {inv_id!r} in batch",
                }
            )
            continue
        seen_ids.add(inv_id)
        accepted.append(validated)

    return accepted, quarantined, table_errors


def validate_payment_batch(
    rows: list[dict[str, Any]],
    headers: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """Validate bank payment rows; return (accepted, quarantined, table_errors)."""
    table_errors: list[str] = []
    if headers is not None:
        missing = sorted(REQUIRED_PAYMENT_COLUMNS - headers)
        if missing:
            table_errors.append(f"Missing required columns: {', '.join(missing)}")
            return [], [], table_errors

    accepted: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for row in rows:
        try:
            validated = PaymentContractRow.model_validate(row).model_dump()
        except ValidationError as exc:
            quarantined.append({"raw_payload": row, "errors": _format_errors(exc)})
            continue

        pay_id = validated["payment_id"]
        if pay_id in seen_ids:
            quarantined.append(
                {
                    "raw_payload": row,
                    "errors": f"payment_id: duplicate payment_id {pay_id!r} in batch",
                }
            )
            continue
        seen_ids.add(pay_id)
        accepted.append(validated)

    return accepted, quarantined, table_errors
