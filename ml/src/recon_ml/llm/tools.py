"""Read-only live database and documentation tools for the ReconFlow assistant (Module 21)."""
from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from recon_ml.serve import model_status

STATUSES = ("open", "matched", "exception")
ID_PATTERN = r"^INV-\d{3,}$"


class CountArgs(BaseModel):
    status: Literal["open", "matched", "exception"]


class InvoiceArgs(BaseModel):
    invoice_id: str = Field(pattern=ID_PATTERN)


class ExceptionsArgs(BaseModel):
    category: str | None = Field(default=None, max_length=60)
    limit: int = Field(default=5, ge=1, le=20)


class EmptyArgs(BaseModel):
    pass


class SearchDocsArgs(BaseModel):
    query: str = Field(min_length=3, max_length=300)
    k: int = Field(default=3, ge=1, le=8)


DATA_KINDS = ("vendor", "invoice", "payment", "exception", "source", "sync", "run", "overview")


RANK_METRICS = ("open_exceptions", "total_exceptions", "invoice_count", "invoice_amount", "unpaid_amount")


class RankVendorsArgs(BaseModel):
    metric: Literal["open_exceptions", "total_exceptions", "invoice_count", "invoice_amount", "unpaid_amount"]
    limit: int = Field(default=5, ge=1, le=10)
    origin: str | None = Field(default=None, max_length=50)


class SearchDataArgs(BaseModel):
    query: str = Field(min_length=3, max_length=300)
    kinds: list[Literal["vendor", "invoice", "payment", "exception", "source", "sync", "run", "overview"]] | None = Field(
        default=None, max_length=8
    )
    k: int = Field(default=5, ge=1, le=10)


class VendorSummaryArgs(BaseModel):
    vendor: str | None = Field(default=None, min_length=1, max_length=100)
    limit: int = Field(default=10, ge=1, le=100)


class Toolbox:
    """Read-only tools bound to ReconFlow's live SQL repositories, doc retriever and synced-data index."""

    def __init__(
        self,
        invoice_repo: Any,
        recon_repo: Any,
        retriever: Any,
        data_index: Any | None = None,
        vendor_repo: Any | None = None,
    ):
        self.invoice_repo = invoice_repo
        self.recon_repo = recon_repo
        self.retriever = retriever
        self.data_index = data_index
        self.vendor_repo = vendor_repo if vendor_repo is not None else getattr(invoice_repo, "vendor_repo", None)
        self.specs = {
            "count_invoices_by_status": (
                "Count live invoices for one status (open, matched, exception).",
                CountArgs,
                self.count_invoices_by_status,
            ),
            "get_invoice": (
                "Fetch one live invoice by ID, e.g. INV-001.",
                InvoiceArgs,
                self.get_invoice,
            ),
            "list_open_exceptions": (
                "List active (open/under_review) reconciliation exceptions.",
                ExceptionsArgs,
                self.list_open_exceptions,
            ),
            "dashboard_summary": (
                "Get live reconciliation KPI summary (counts, match rate, exposure, active exceptions).",
                EmptyArgs,
                self.dashboard_summary,
            ),
            "search_docs": (
                "Search project documentation and policies for a how-to or architecture question.",
                SearchDocsArgs,
                self.search_docs,
            ),
            "aging_summary": (
                "Get live unpaid invoice aging buckets and totals.",
                EmptyArgs,
                self.aging_summary,
            ),
            "exception_breakdown": (
                "Count open exceptions grouped by category, severity, and invoice origin.",
                EmptyArgs,
                self.exception_breakdown,
            ),
            "vendor_summary": (
                "Get unpaid exposure, invoice count, match rate, and contact flag for a vendor or top vendors.",
                VendorSummaryArgs,
                self.vendor_summary,
            ),
            "get_model_status": (
                "Get the advisory risk model deployment, target, threshold, and calibration status.",
                EmptyArgs,
                self.get_model_status,
            ),
        }
        if data_index is not None:
            self.specs["search_data"] = (
                "Semantic search over the synced data: vendors, invoices, payments, exceptions (with how they were "
                f"resolved), data-source digests and sync runs. Optional kinds filter: {', '.join(DATA_KINDS)}; leave "
                "kinds empty unless the question names one kind (a question about a sync is about 'sync' events, not "
                "'run' reconciliation runs; use both or neither when unsure).",
                SearchDataArgs,
                self.search_data,
            )

        if data_index is not None and hasattr(data_index, "rank_vendors"):
            self.specs["rank_vendors"] = (
                "Exact ranking of vendors (top N) by one metric: open_exceptions, total_exceptions, invoice_count, "
                "invoice_amount or unpaid_amount; optional origin (data source id) filter. Use for 'which vendor has "
                "the most/highest ...' questions.",
                RankVendorsArgs,
                self.rank_vendors,
            )

        if data_index is not None and hasattr(data_index, "source_summary"):
            self.specs["source_summary"] = (
                "Exact per-data-source totals (invoices, vendors, amount, matched/open/exception counts, exception rate, "
                "last ingested). Use to compare sources or say what each feed brought in; no arguments.",
                EmptyArgs,
                self.source_summary,
            )

    def source_summary(self, _args: EmptyArgs) -> dict[str, Any]:
        return {"sources": self.data_index.source_summary()}

    def rank_vendors(self, args: RankVendorsArgs) -> dict[str, Any]:
        rows = self.data_index.rank_vendors(args.metric, args.limit, args.origin)
        return {"metric": args.metric, "origin": args.origin, "ranking": rows}

    def describe(self) -> str:
        return "\n".join(
            f"- {name}: {desc} Arguments: {json.dumps(model.model_json_schema()['properties'])}"
            for name, (desc, model, _) in self.specs.items()
        )

    def count_invoices_by_status(self, args: CountArgs) -> dict[str, Any]:
        _items, total = self.invoice_repo.list_page(status=args.status, limit=1, offset=0)
        return {"status": args.status, "count": total}

    def get_invoice(self, args: InvoiceArgs) -> dict[str, Any]:
        row = self.invoice_repo.get(args.invoice_id)
        if row is None:
            return {"found": False, "invoice_id": args.invoice_id}
        return {
            "found": True,
            "invoice_id": row["invoice_id"],
            "vendor": row["vendor"],
            "amount": float(row["amount"]),
            "due_date": str(row["due_date"]),
            "status": row["status"],
            "notes": row.get("notes"),
        }

    def list_open_exceptions(self, args: ExceptionsArgs) -> dict[str, Any]:
        rows = self.recon_repo.list_exceptions(status="open", category=args.category)
        items = [
            {
                "exception_id": r["exception_id"],
                "category": r["category"],
                "severity": r["severity"],
                "invoice_id": r.get("invoice_id"),
                "payment_id": r.get("payment_id"),
                "detail": r["detail"],
            }
            for r in rows[: args.limit]
        ]
        return {"count": len(rows), "items": items}

    def dashboard_summary(self, _args: EmptyArgs) -> dict[str, Any]:
        summary = self.recon_repo.dashboard_summary()
        return {
            "total_invoices": summary["total_invoices"],
            "total_payments": summary["total_payments"],
            "matched_invoices": summary["matched_invoices"],
            "open_invoices": summary["open_invoices"],
            "exception_invoices": summary["exception_invoices"],
            "match_rate_percent": summary["match_rate_percent"],
            "open_exposure_amount": summary["open_exposure_amount"],
            "active_exceptions_count": summary["active_exceptions_count"],
            "quarantine_pending_count": summary["quarantine_pending_count"],
        }

    def search_docs(self, args: SearchDocsArgs) -> dict[str, Any]:
        chunks = self.retriever.search(args.query, k=args.k)
        return {"extracts": [{"id": c.id, "text": c.text} for c in chunks]}

    def search_data(self, args: SearchDataArgs) -> dict[str, Any]:
        hits = self.data_index.search(args.query, k=args.k, kinds=args.kinds)
        return {"extracts": [{"id": h.key, "kind": h.kind, "text": h.text} for h in hits]}

    def aging_summary(self, _args: EmptyArgs) -> dict[str, Any]:
        return self.recon_repo.dashboard_aging()

    def exception_breakdown(self, _args: EmptyArgs) -> dict[str, Any]:
        rows = self.recon_repo.list_exceptions(status="open")
        by_category: dict[str, int] = {}
        by_severity: dict[str, int] = {}
        by_origin: dict[str, int] = {}
        origins: dict[str, str] = {}

        for row in rows:
            category = str(row["category"])
            severity = str(row["severity"])
            invoice_id = row.get("invoice_id")
            if invoice_id and invoice_id not in origins:
                invoice = self.invoice_repo.get(invoice_id)
                origins[invoice_id] = str(invoice.get("origin") or "unknown") if invoice else "unknown"
            origin = origins.get(invoice_id, "unknown") if invoice_id else "unknown"
            by_category[category] = by_category.get(category, 0) + 1
            by_severity[severity] = by_severity.get(severity, 0) + 1
            by_origin[origin] = by_origin.get(origin, 0) + 1

        return {
            "count": len(rows),
            "by_category": dict(sorted(by_category.items())),
            "by_severity": dict(sorted(by_severity.items())),
            "by_origin": dict(sorted(by_origin.items())),
        }

    def vendor_summary(self, args: VendorSummaryArgs) -> dict[str, Any]:
        if self.vendor_repo is None:
            return {"error": "vendor summary is unavailable: no vendor repository is configured"}

        summaries = self.vendor_repo.list_summaries()
        if args.vendor is not None:
            requested = args.vendor.strip().casefold()
            summaries = [row for row in summaries if row["name"].strip().casefold() == requested]
        else:
            summaries.sort(key=lambda row: (-float(row["total_amount"]), row["name"].casefold()))

        items = []
        for row in summaries[: args.limit]:
            invoice_count = int(row["invoice_count"])
            matched_count = int(row["matched_count"])
            items.append(
                {
                    "vendor": row["name"],
                    "invoice_count": invoice_count,
                    "exposure": self._vendor_exposure(row["name"]),
                    "match_rate_percent": round(matched_count / invoice_count * 100, 1) if invoice_count else 0.0,
                    "do_not_contact": bool(row["do_not_contact"]),
                }
            )
        return {"count": len(items), "items": items}

    def _vendor_exposure(self, vendor: str) -> float:
        """Sum only open and exception invoices, matching dashboard open exposure."""
        exposure = 0.0
        offset = 0
        page_size = 500
        while True:
            rows, total = self.invoice_repo.list_page(vendor=vendor, limit=page_size, offset=offset)
            exposure += sum(
                float(row["amount"]) for row in rows if row["status"] in {"open", "exception"}
            )
            offset += len(rows)
            if not rows or offset >= total:
                break
        return round(exposure, 2)

    @staticmethod
    def get_model_status(_args: EmptyArgs) -> dict[str, Any]:
        status = model_status()
        return {
            "deployed": status["deployed"],
            "model": status["model"],
            "target_mode": status["target_mode"],
            "threshold": status["threshold"],
            "calibrated": status["calibrated"],
            "score_warning": status["score_warning"],
        }

    def run(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """Validate arguments and run a read-only tool without raising."""
        if name not in self.specs:
            return {"error": f"unknown tool: {name}"}
        _desc, model, function = self.specs[name]
        if not isinstance(args, dict):
            return {"error": f"bad arguments for {name}: arguments must be an object"}
        try:
            checked = model(**args)
        except ValidationError as err:
            return {"error": f"bad arguments for {name}: {err.errors()[0]['msg']}"}
        return function(checked)


def find_invoice_id(text: str) -> str | None:
    match = re.search(ID_PATTERN.strip("^$"), text, flags=re.IGNORECASE)
    return match.group(0).upper() if match else None
