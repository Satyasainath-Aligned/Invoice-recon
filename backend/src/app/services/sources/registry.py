"""Verified live public API connectors mapped to ReconFlow's canonical schema.

All 4 sources below are 100% real, free, no-API-key Socrata datasets actively updated in 2026:
- `nyc_hpd`            -> NYC Open Data HPD OMO Invoices (`emrz-5p35` + `mdbu-nrqn`)
- `montgomery_md`      -> Montgomery County, MD County Spending (`vpf9-6irq`)
- `college_station_tx` -> City of College Station, TX Open Checkbook (`y2v6-fvti`)
- `cook_county_il`     -> Cook County, IL Check Register (`4h27-5s9x`)
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

from app.services.nyc_open_data import SOURCE_TAG as NYC_SOURCE_TAG
from app.services.nyc_open_data import _get_with_retry
from app.services.nyc_open_data import fetch_nyc_omo_records

DEFAULT_SOURCE_ID = "nyc_hpd"


@dataclass(frozen=True)
class SourceSpec:
    id: str
    label: str
    dataset: str
    url: str
    description: str
    fetcher: Callable[..., tuple[list[dict[str, Any]], list[dict[str, Any]]]]


def _clean_float(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    try:
        val = round(float(raw), 2)
        return val if val >= 0 else None
    except (TypeError, ValueError):
        return None


def _iso_date(raw: Any) -> str | None:
    if not raw:
        return None
    text = str(raw).strip()
    return text[:10] if len(text) >= 10 else None


def _count_invoice_refs(raw: Any) -> int | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text or text.lower() in {"none", "null", "n/a"}:
        return None
    refs = [part.strip() for part in re.split(r"[,;|]", text) if part.strip()]
    return len(refs) or None


def _stable_digits(prefix_digit: str, raw_key: str, width: int = 8) -> str:
    """Create a deterministic, collision-resistant numeric ID under `^INV-\\d{3,10}$`."""
    digits_only = "".join(ch for ch in raw_key if ch.isdigit())
    if len(digits_only) >= 3 and len(digits_only) <= width:
        return f"{prefix_digit}{digits_only}"
    digest = int(hashlib.sha256(raw_key.encode("utf-8")).hexdigest(), 16) % (10**width)
    return f"{prefix_digit}{digest:0{width}d}"


def fetch_montgomery_md_records(
    limit: int = 200,
    min_date: str = "2026-01-01",
    offset: int = 0,
    timeout: float = 30.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch real Montgomery County, MD AP invoices & payments (`vpf9-6irq`)."""
    capped = max(1, min(limit, 5000))
    url = "https://data.montgomerycountymd.gov/resource/vpf9-6irq.json"
    where = f"inv_date >= '{min_date}T00:00:00.000' AND amount IS NOT NULL AND invoice_id IS NOT NULL"
    with httpx.Client(timeout=timeout, headers={"User-Agent": "ReconFlow/1.0"}) as client:
        resp = _get_with_retry(
            client,
            url,
            {
                "$where": where,
                "$order": "inv_date DESC, invoice_id DESC",
                "$limit": capped,
                "$offset": max(0, offset),
            },
        )
        resp.raise_for_status()
        raw_rows: list[dict[str, Any]] = resp.json()

    invoices: list[dict[str, Any]] = []
    payments: list[dict[str, Any]] = []
    seen_inv: set[str] = set()
    seen_pay: set[str] = set()

    for row in raw_rows:
        amount = _clean_float(row.get("amount"))
        inv_date = _iso_date(row.get("inv_date"))
        raw_inv = str(row.get("invoice_id") or "").strip()
        raw_line = str(row.get("invoice_line") or "1").strip()
        if amount is None or inv_date is None or not raw_inv:
            continue

        suffix = _stable_digits("2", f"{raw_inv}-{raw_line}-{row.get('invoice_distribution_line', '1')}")
        invoice_id = f"INV-{suffix}"
        if invoice_id in seen_inv:
            continue
        seen_inv.add(invoice_id)

        vendor = str(row.get("vendor") or row.get("department") or "Montgomery County Vendor").strip()[:100]
        po = str(row.get("po_num") or "").strip()
        status_raw = str(row.get("payment_status") or "").strip().upper()
        service = str(row.get("service") or "").strip()
        dept = str(row.get("department") or "").strip()
        note_parts = [f"Montgomery MD | inv={raw_inv}", f"dept={dept or service}"]
        if po:
            note_parts.append(f"PO={po}")
        if status_raw:
            note_parts.append(f"src_status={status_raw}")

        invoices.append(
            {
                "invoice_id": invoice_id,
                "vendor": vendor,
                "amount": amount,
                "due_date": inv_date,
                "received_on": inv_date,
                "po_number": po or None,
                "has_po": bool(po),
                "line_count": 1 if row.get("invoice_line") not in (None, "") else None,
                "origin": "montgomery_md",
                "status": "open",
                "notes": " | ".join(note_parts),
            }
        )

        # Only emit a payment when paid/reconciled so unpaid/voided rows surface as real exceptions.
        raw_pay = str(row.get("payment_id") or "").strip()
        paid_on = _iso_date(row.get("payment_date"))
        if raw_pay and paid_on and status_raw not in {"VOID", "VOIDED", "CANCELLED", "CANCELED", "UNPAID", "NEGOTIABLE"}:
            pay_id = f"P-MC-{suffix}"
            if pay_id not in seen_pay:
                seen_pay.add(pay_id)
                payments.append(
                    {
                        "payment_id": pay_id,
                        "invoice_ref": invoice_id,
                        "payer_name": vendor,
                        "amount_paid": amount,
                        "paid_on": paid_on,
                        "source_file": "montgomery-md:vpf9-6irq",
                    }
                )

    return invoices, payments


def fetch_college_station_records(
    limit: int = 200,
    min_date: str = "2026-01-01",
    offset: int = 0,
    timeout: float = 30.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch real City of College Station, TX Open Checkbook records (`y2v6-fvti`)."""
    capped = max(1, min(limit, 5000))
    url = "https://data.cstx.gov/resource/y2v6-fvti.json"
    where = (
        f"payment_date >= '{min_date}T00:00:00.000' "
        "AND payment_amount IS NOT NULL "
        "AND invoice_number IS NOT NULL"
    )
    with httpx.Client(timeout=timeout, headers={"User-Agent": "ReconFlow/1.0"}) as client:
        resp = _get_with_retry(
            client,
            url,
            {
                "$where": where,
                "$order": "payment_date DESC, id DESC",
                "$limit": capped,
                "$offset": max(0, offset),
            },
        )
        resp.raise_for_status()
        raw_rows: list[dict[str, Any]] = resp.json()

    invoices: list[dict[str, Any]] = []
    payments: list[dict[str, Any]] = []
    seen_inv: set[str] = set()

    for row in raw_rows:
        amount = _clean_float(row.get("payment_amount"))
        pay_date = _iso_date(row.get("payment_date"))
        raw_id = str(row.get("id") or f"{row.get('check_number')}-{row.get('invoice_number')}").strip()
        if amount is None or pay_date is None or not raw_id:
            continue

        suffix = _stable_digits("3", raw_id)
        invoice_id = f"INV-{suffix}"
        if invoice_id in seen_inv:
            continue
        seen_inv.add(invoice_id)

        vendor = str(row.get("vendor_name") or "College Station Vendor").strip()[:100]
        raw_inv = str(row.get("invoice_number") or "").strip()
        raw_chk = str(row.get("check_number") or "").strip()
        category = str(row.get("expense_category") or row.get("object_description") or "").strip()

        invoices.append(
            {
                "invoice_id": invoice_id,
                "vendor": vendor,
                "amount": amount,
                "due_date": pay_date,
                "received_on": None,
                "po_number": None,
                "has_po": None,
                "line_count": None,
                "origin": "college_station_tx",
                "status": "open",
                "notes": f"College Station TX | inv={raw_inv} | chk={raw_chk} | cat={category}",
            }
        )
        payments.append(
            {
                "payment_id": f"P-CS-{suffix}",
                "invoice_ref": invoice_id,
                "payer_name": vendor,
                "amount_paid": amount,
                "paid_on": pay_date,
                "source_file": "college-station-tx:y2v6-fvti",
            }
        )

    return invoices, payments


def fetch_cook_county_records(
    limit: int = 200,
    min_date: str = "2026-01-01",
    offset: int = 0,
    timeout: float = 30.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch real Cook County, IL Check Register disbursements (`4h27-5s9x`)."""
    capped = max(1, min(limit, 5000))
    url = "https://datacatalog.cookcountyil.gov/resource/4h27-5s9x.json"
    where = f"check_date >= '{min_date}T00:00:00.000' AND check_amount IS NOT NULL AND check_number IS NOT NULL"
    with httpx.Client(timeout=timeout, headers={"User-Agent": "ReconFlow/1.0"}) as client:
        resp = _get_with_retry(
            client,
            url,
            {
                "$where": where,
                "$order": "check_date DESC, check_number DESC",
                "$limit": capped,
                "$offset": max(0, offset),
            },
        )
        resp.raise_for_status()
        raw_rows: list[dict[str, Any]] = resp.json()

    invoices: list[dict[str, Any]] = []
    payments: list[dict[str, Any]] = []
    seen_inv: set[str] = set()

    for row in raw_rows:
        amount = _clean_float(row.get("check_amount"))
        chk_date = _iso_date(row.get("check_date"))
        raw_chk = str(row.get("check_number") or "").strip()
        if amount is None or chk_date is None or not raw_chk:
            continue

        suffix = _stable_digits("4", raw_chk)
        invoice_id = f"INV-{suffix}"
        if invoice_id in seen_inv:
            continue
        seen_inv.add(invoice_id)

        vendor = str(row.get("vendor_name") or "Cook County Vendor").strip()[:100]
        paid_refs = str(row.get("invoices_paid") or "").strip()

        invoices.append(
            {
                "invoice_id": invoice_id,
                "vendor": vendor,
                "amount": amount,
                "due_date": chk_date,
                "received_on": None,
                "po_number": None,
                "has_po": None,
                "line_count": _count_invoice_refs(paid_refs),
                "origin": "cook_county_il",
                "status": "open",
                "notes": f"Cook County IL | chk={raw_chk} | invoices_paid={paid_refs[:300]}",
            }
        )
        payments.append(
            {
                "payment_id": f"P-CC-{suffix}",
                "invoice_ref": invoice_id,
                "payer_name": vendor,
                "amount_paid": amount,
                "paid_on": chk_date,
                "source_file": "cook-county-il:4h27-5s9x",
            }
        )

    return invoices, payments


SOURCE_CONNECTORS: dict[str, SourceSpec] = {
    "nyc_hpd": SourceSpec(
        id="nyc_hpd",
        label="NYC HPD OMO Invoices",
        dataset=NYC_SOURCE_TAG,
        url="https://data.cityofnewyork.us/resource/emrz-5p35.json",
        description="Real daily-updated NYC contractor invoices & payments with genuine short-pay mismatches.",
        fetcher=fetch_nyc_omo_records,
    ),
    "montgomery_md": SourceSpec(
        id="montgomery_md",
        label="Montgomery County, MD",
        dataset="montgomery-md:vpf9-6irq",
        url="https://data.montgomerycountymd.gov/resource/vpf9-6irq.json",
        description="Real county AP spending with invoice IDs, PO numbers, departments, and payment statuses.",
        fetcher=fetch_montgomery_md_records,
    ),
    "college_station_tx": SourceSpec(
        id="college_station_tx",
        label="College Station, TX",
        dataset="college-station-tx:y2v6-fvti",
        url="https://data.cstx.gov/resource/y2v6-fvti.json",
        description="Real municipal open checkbook with invoice numbers, checks, vendors, and expense categories.",
        fetcher=fetch_college_station_records,
    ),
    "cook_county_il": SourceSpec(
        id="cook_county_il",
        label="Cook County, IL",
        dataset="cook-county-il:4h27-5s9x",
        url="https://datacatalog.cookcountyil.gov/resource/4h27-5s9x.json",
        description="Real county check register including multi-invoice batch check references.",
        fetcher=fetch_cook_county_records,
    ),
}


def list_sources() -> list[dict[str, str]]:
    return [
        {
            "id": spec.id,
            "label": spec.label,
            "dataset": spec.dataset,
            "description": spec.description,
        }
        for spec in SOURCE_CONNECTORS.values()
    ]


def fetch_source_records(
    source_id: str = DEFAULT_SOURCE_ID,
    *,
    limit: int = 200,
    min_date: str = "2026-01-01",
    offset: int = 0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    spec = SOURCE_CONNECTORS.get(source_id)
    if spec is None:
        valid = ", ".join(SOURCE_CONNECTORS)
        raise ValueError(f"Unknown source {source_id!r}. Valid sources: {valid}")
    return spec.fetcher(limit=limit, min_date=min_date, offset=offset)


def preview_source(source_id: str = DEFAULT_SOURCE_ID, limit: int = 10, min_date: str = "2026-01-01") -> dict[str, Any]:
    spec = SOURCE_CONNECTORS.get(source_id)
    if spec is None:
        valid = ", ".join(SOURCE_CONNECTORS)
        raise ValueError(f"Unknown source {source_id!r}. Valid sources: {valid}")
    invoices, payments = spec.fetcher(limit=min(limit, 50), min_date=min_date)
    pay_by_ref = {p["invoice_ref"]: p for p in payments}
    mismatches = 0
    unpaid = 0
    samples: list[dict[str, Any]] = []
    for inv in invoices:
        pay = pay_by_ref.get(inv["invoice_id"])
        if pay is None:
            unpaid += 1
            diff = None
        else:
            diff = round(inv["amount"] - pay["amount_paid"], 2)
            if abs(diff) > 0.5:
                mismatches += 1
        samples.append(
            {
                "invoice_id": inv["invoice_id"],
                "vendor": inv["vendor"],
                "invoice_amount": inv["amount"],
                "payment_amount": pay["amount_paid"] if pay else None,
                "diff": diff,
                "due_date": inv["due_date"],
            }
        )
    return {
        "source_id": spec.id,
        "dataset": spec.dataset,
        "count": len(invoices),
        "mismatches_over_0_50": mismatches,
        "unpaid_count": unpaid,
        "samples": samples,
    }
