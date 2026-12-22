"""Read-only MCP server (stdio) exposing ReconFlow's live tools & multi-source previews.

Run with an MCP client (Claude Desktop, Cursor, Copilot, etc.) via:
    uv run python mcp_server.py
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_ROOT / "src"))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from app.core.ml_bridge import ensure_ml_on_path  # noqa: E402
from app.main import app  # noqa: E402
from app.services.sources import list_sources, preview_source  # noqa: E402

# Keep MCP stdio JSON-RPC on stdout clean by sending Python/HTTP logs to stderr.
for _handler in logging.getLogger().handlers:
    if isinstance(_handler, logging.StreamHandler):
        _handler.setStream(sys.stderr)

ensure_ml_on_path()
from recon_ml.llm.tools import Toolbox  # noqa: E402

toolbox = Toolbox(
    invoice_repo=app.state.invoice_repo,
    recon_repo=app.state.recon_repo,
    retriever=app.state.retriever,
)

server = MCPServer(
    "reconflow-assistant",
    instructions=(
        "Read-only MCP tools for ReconFlow invoice & payment reconciliation, "
        "plus live previews across multiple real public government invoice/payment feeds."
    ),
)


@server.tool(description="Count live ReconFlow invoices for one status (open, matched, exception).")
def count_invoices_by_status(status: str) -> dict[str, Any]:
    return toolbox.run("count_invoices_by_status", {"status": status})


@server.tool(description="Fetch one live ReconFlow invoice by ID, e.g. INV-2538661.")
def get_invoice(invoice_id: str) -> dict[str, Any]:
    return toolbox.run("get_invoice", {"invoice_id": invoice_id})


@server.tool(description="List active (open/under_review) reconciliation exceptions.")
def list_open_exceptions(category: str | None = None, limit: int = 5) -> dict[str, Any]:
    args: dict[str, Any] = {"limit": limit}
    if category is not None:
        args["category"] = category
    return toolbox.run("list_open_exceptions", args)


@server.tool(description="Get live ReconFlow KPI summary (counts, match rate, exposure, active exceptions).")
def dashboard_summary() -> dict[str, Any]:
    return toolbox.run("dashboard_summary", {})


@server.tool(description="Search ReconFlow project documentation and policies for a how-to or architecture question.")
def search_docs(query: str, k: int = 3) -> dict[str, Any]:
    return toolbox.run("search_docs", {"query": query, "k": k})


@server.tool(description="List all live public real-data connectors available in ReconFlow.")
def list_data_sources() -> list[dict[str, str]]:
    return list_sources()


@server.tool(
    description=(
        "Fetch a live read-only preview of real public invoices/payments from one source: "
        "nyc_hpd, montgomery_md, college_station_tx, or cook_county_il."
    )
)
def preview_data_source(source: str = "nyc_hpd", limit: int = 10) -> dict[str, Any]:
    return preview_source(source_id=source, limit=limit)


@server.tool(description="Fetch a live read-only preview of real NYC Open Data HPD OMO invoices & mismatches.")
def preview_nyc_invoices(limit: int = 10) -> dict[str, Any]:
    return preview_source(source_id="nyc_hpd", limit=limit)


if __name__ == "__main__":
    server.run()
