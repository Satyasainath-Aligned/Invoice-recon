"""Real-world invoice & payment retriever using NYC Open Data (Socrata API, zero key).

Datasets joined:
- `emrz-5p35` — Invoices for Open Market Order (OMO) Charges (updated daily by NYC HPD)
- `mdbu-nrqn` — Open Market Order (OMO) Charges (provides real work type & borough)
"""
from __future__ import annotations

import json
import random
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import httpx

OMO_INVOICES_URL = "https://data.cityofnewyork.us/resource/emrz-5p35.json"
OMO_CHARGES_URL = "https://data.cityofnewyork.us/resource/mdbu-nrqn.json"
SOURCE_TAG = "nyc-open-data:emrz-5p35"
# Prefix written into `invoices.notes` by this module; used to find the newest synced invoice date.
NOTES_PREFIX = "NYC HPD OMO"
RETRYABLE_STATUS = {429}


def _get_with_retry(
    client: httpx.Client,
    url: str,
    params: dict[str, Any],
    *,
    retries: int = 3,
    backoff: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> httpx.Response:
    """GET with exponential backoff + jitter on transport errors, timeouts, 429 and 5xx."""
    for attempt in range(retries + 1):
        try:
            resp = client.get(url, params=params)
        except httpx.TransportError:
            if attempt == retries:
                raise
        else:
            retryable_status = resp.status_code in RETRYABLE_STATUS or 500 <= resp.status_code < 600
            if not retryable_status or attempt == retries:
                return resp
        sleep(backoff * (2**attempt) + random.uniform(0.0, 0.25))
    raise RuntimeError("unreachable")  # pragma: no cover


def _clean_float(raw: Any) -> float | None:
    if raw is None or raw == "":
        return None
    try:
        return round(float(raw), 2)
    except (TypeError, ValueError):
        return None


def _iso_date(raw: Any) -> str | None:
    if not raw:
        return None
    text = str(raw).strip()
    return text[:10] if len(text) >= 10 else None


def _fetch_omo_metadata(client: httpx.Client, omo_numbers: list[str]) -> dict[str, str]:
    """Resolve `omonumber -> 'Work Type - Borough'` from companion dataset `mdbu-nrqn`."""
    mapping: dict[str, str] = {}
    unique_omos = sorted({o.strip().upper() for o in omo_numbers if o and o.strip()})
    chunk_size = 80
    for idx in range(0, len(unique_omos), chunk_size):
        chunk = unique_omos[idx : idx + chunk_size]
        quoted = ",".join("'" + o.replace("'", "") + "'" for o in chunk)
        try:
            resp = _get_with_retry(
                client,
                OMO_CHARGES_URL,
                {
                    "$where": f"omonumber IN ({quoted})",
                    "$select": "omonumber,worktypegeneral,boro",
                    "$limit": len(chunk) * 2,
                },
            )
            if resp.status_code != 200:
                continue
            for row in resp.json():
                omo = str(row.get("omonumber") or "").strip().upper()
                work = str(row.get("worktypegeneral") or "").strip().title()
                boro = str(row.get("boro") or "").strip().title()
                if not omo:
                    continue
                if work and boro:
                    mapping[omo] = f"{work} - {boro}"
                elif work:
                    mapping[omo] = work
                elif boro:
                    mapping[omo] = f"HPD Repair - {boro}"
        except httpx.HTTPError:
            continue
    return mapping


def _fallback_vendor(omo_number: str) -> str:
    prefix = (omo_number or "")[:2].upper()
    labels = {
        "ER": "Emergency Repair - HPD",
        "EL": "Electrical - HPD",
        "EP": "Plumbing - HPD",
        "DM": "Demolition - HPD",
        "HE": "Heating - HPD",
        "BL": "Boiler Repair - HPD",
    }
    return labels.get(prefix, "NYC HPD Contractor")


def _fetch_raw_page(
    client: httpx.Client, *, min_date: str, limit: int, offset: int
) -> list[dict[str, Any]]:
    """Fetch one page of raw invoice rows (newest first) with retry/backoff."""
    where_clause = (
        f"invoicedate >= '{min_date}T00:00:00.000' "
        "AND invoicebillamount IS NOT NULL "
        "AND paymentid IS NOT NULL"
    )
    resp = _get_with_retry(
        client,
        OMO_INVOICES_URL,
        {
            "$where": where_clause,
            "$order": "invoicedate DESC, unique_key DESC",
            "$limit": max(1, min(limit, 5000)),
            "$offset": max(0, offset),
        },
    )
    resp.raise_for_status()
    return resp.json()


def fetch_nyc_omo_records(
    limit: int = 500,
    min_date: str = "2026-01-01",
    offset: int = 0,
    timeout: float = 30.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Fetch real invoices & payments from NYC Open Data and map to ReconFlow's schema."""
    with httpx.Client(timeout=timeout, headers={"User-Agent": "ReconFlow/1.0"}) as client:
        raw_rows = _fetch_raw_page(client, min_date=min_date, limit=limit, offset=offset)
        omo_meta = _fetch_omo_metadata(client, [str(r.get("omonumber") or "") for r in raw_rows])
    return _map_rows(raw_rows, omo_meta)


def fetch_nyc_omo_since(
    since: str | None = None,
    *,
    limit: int = 2000,
    page_size: int = 500,
    overlap_days: int = 7,
    default_min_date: str = "2026-01-01",
    timeout: float = 30.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Incremental, paged fetch of everything newer than `since` (minus an overlap window).

    `since` is the newest invoice date already stored. The overlap re-reads recent days so late
    corrections are picked up; upserts are idempotent, so re-reading is harmless. Without `since`
    the newest `limit` rows on/after `default_min_date` are fetched. Stops at `limit` rows, or
    when a page comes back short.
    """
    if since:
        min_date = (date.fromisoformat(since[:10]) - timedelta(days=max(0, overlap_days))).isoformat()
    else:
        min_date = default_min_date
    limit = max(1, min(limit, 20000))
    page_size = max(1, min(page_size, 5000))

    invoices: dict[str, dict[str, Any]] = {}
    payments: dict[str, dict[str, Any]] = {}
    offset = 0
    with httpx.Client(timeout=timeout, headers={"User-Agent": "ReconFlow/1.0"}) as client:
        while offset < limit:
            want = min(page_size, limit - offset)
            raw_rows = _fetch_raw_page(client, min_date=min_date, limit=want, offset=offset)
            if not raw_rows:
                break
            omo_meta = _fetch_omo_metadata(client, [str(r.get("omonumber") or "") for r in raw_rows])
            page_inv, page_pay = _map_rows(raw_rows, omo_meta)
            invoices.update({r["invoice_id"]: r for r in page_inv})
            payments.update({r["payment_id"]: r for r in page_pay})
            offset += len(raw_rows)
            if len(raw_rows) < want:
                break
    return list(invoices.values()), list(payments.values())


def _map_rows(
    raw_rows: list[dict[str, Any]], omo_meta: dict[str, str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Map raw NYC rows to ReconFlow invoice and payment dicts, skipping unusable rows."""
    invoices: list[dict[str, Any]] = []
    payments: list[dict[str, Any]] = []

    for row in raw_rows:
        pay_id_raw = "".join(ch for ch in str(row.get("paymentid") or "") if ch.isdigit())
        if len(pay_id_raw) < 3 or len(pay_id_raw) > 10:
            continue
        bill_amount = _clean_float(row.get("invoicebillamount"))
        inv_date = _iso_date(row.get("invoicedate"))
        if bill_amount is None or inv_date is None:
            continue

        omo = str(row.get("omonumber") or "").strip().upper()
        vendor = omo_meta.get(omo) or _fallback_vendor(omo)
        invoice_id = f"INV-{pay_id_raw}"
        unique_key = str(row.get("unique_key") or "").strip()
        raw_status = str(row.get("invoicestatus") or "").strip()

        invoices.append(
            {
                "invoice_id": invoice_id,
                "vendor": vendor[:100],
                "amount": bill_amount,
                "due_date": inv_date,
                "received_on": inv_date,
                "origin": "nyc_hpd",
                "po_number": None,
                "has_po": None,
                "line_count": None,
                "status": "open",
                "notes": f"{NOTES_PREFIX} {omo} | key={unique_key} | src_status={raw_status}",
            }
        )

        pay_amount = _clean_float(row.get("invoicepayamount"))
        if pay_amount is not None:
            paid_on = _iso_date(row.get("datetransferdof")) or inv_date
            payments.append(
                {
                    "payment_id": f"P-{pay_id_raw}",
                    "invoice_ref": invoice_id,
                    "payer_name": vendor[:100],
                    "amount_paid": pay_amount,
                    "paid_on": paid_on,
                    "source_file": SOURCE_TAG,
                }
            )

    return invoices, payments


def preview_nyc_omo_records(limit: int = 10, min_date: str = "2026-01-01") -> dict[str, Any]:
    """Read-only live preview showing matched vs mismatched real NYC invoices."""
    invoices, payments = fetch_nyc_omo_records(limit=min(limit, 50), min_date=min_date)
    pay_by_ref = {p["invoice_ref"]: p for p in payments}
    mismatches = 0
    samples: list[dict[str, Any]] = []
    for inv in invoices:
        pay = pay_by_ref.get(inv["invoice_id"])
        diff = round(inv["amount"] - pay["amount_paid"], 2) if pay else None
        if diff is not None and abs(diff) > 0.5:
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
        "source": SOURCE_TAG,
        "count": len(invoices),
        "mismatches_over_0_50": mismatches,
        "samples": samples,
    }


def to_json_bytes(records: list[dict[str, Any]]) -> bytes:
    return json.dumps(records).encode("utf-8")
