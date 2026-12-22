"""Read-only MCP server (stdio) exposing ReconFlow's live tools & multi-source previews.

Shared factory `build_mcp_server()` is reused by both:
- `mcp_server.py`      (local stdio transport: `uv run python mcp_server.py`)
- `mcp_http_server.py` (remote Streamable HTTP transport with Bearer JWT RBAC)

All tools are strictly read-only (`readOnlyHint=True`, `destructiveHint=False`).
Every tool present on `Toolbox.specs` is auto-registered so future read-only tools
(e.g. `aging_summary`, `exception_breakdown`, `vendor_summary`, `get_model_status`)
are exposed automatically with typed schemas.
"""
from __future__ import annotations

import contextvars
import inspect
import logging
import sys
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT / "src"))

from mcp.server.mcpserver import MCPServer  # noqa: E402
from mcp.types import ToolAnnotations  # noqa: E402

from app.core.ml_bridge import ensure_ml_on_path  # noqa: E402
from app.services.sources import list_sources, preview_source  # noqa: E402

ensure_ml_on_path()
from recon_ml.llm.tools import Toolbox  # noqa: E402

logger = logging.getLogger("app.mcp")

# Populated by mcp_http_server.py per authenticated request; stays "stdio-local" over stdio.
MCP_CALLER: contextvars.ContextVar[dict[str, str]] = contextvars.ContextVar(
    "mcp_caller",
    default={"username": "stdio-local", "role": "local"},
)

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
)


def _redirect_logs_to_stderr() -> None:
    """Keep MCP stdio JSON-RPC on stdout clean by sending Python/HTTP logs to stderr."""
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.setStream(sys.stderr)


def _log_tool_call(tool_name: str) -> None:
    caller = MCP_CALLER.get()
    logger.info(
        "MCP tool invoked",
        extra={
            "mcp_tool": tool_name,
            "mcp_user": caller.get("username", "unknown"),
            "mcp_role": caller.get("role", "unknown"),
        },
    )


def _make_toolbox_wrapper(toolbox: Toolbox, tool_name: str, model_cls: type[Any]):
    """Build a typed callable matching `model_cls` fields so MCP emits accurate JSON schemas."""
    params: list[inspect.Parameter] = []
    annotations: dict[str, Any] = {"return": dict[str, Any]}

    for field_name, field_info in model_cls.model_fields.items():
        field_type = field_info.annotation if field_info.annotation is not None else Any
        default = inspect.Parameter.empty if field_info.is_required() else field_info.default
        params.append(
            inspect.Parameter(
                name=field_name,
                kind=inspect.Parameter.KEYWORD_ONLY if not field_info.is_required() else inspect.Parameter.POSITIONAL_OR_KEYWORD,
                default=default,
                annotation=field_type,
            )
        )
        annotations[field_name] = field_type

    # Keep positional-or-keyword before keyword-only parameters for valid Python signatures.
    required_params = [p for p in params if p.default is inspect.Parameter.empty]
    optional_params = [p for p in params if p.default is not inspect.Parameter.empty]

    def _wrapper(**kwargs: Any) -> dict[str, Any]:
        _log_tool_call(tool_name)
        return toolbox.run(tool_name, kwargs)

    _wrapper.__name__ = tool_name
    _wrapper.__qualname__ = tool_name
    _wrapper.__annotations__ = annotations
    _wrapper.__signature__ = inspect.Signature(required_params + optional_params, return_annotation=dict[str, Any])  # type: ignore[attr-defined]
    return _wrapper


def build_mcp_server(fastapi_app: Any | None = None, toolbox: Toolbox | None = None) -> MCPServer:
    """Create a strictly read-only MCPServer wired to ReconFlow's live Toolbox & data sources."""
    if toolbox is None:
        if fastapi_app is None:
            from app.main import app as default_app

            fastapi_app = default_app
        toolbox = Toolbox(
            invoice_repo=fastapi_app.state.invoice_repo,
            recon_repo=fastapi_app.state.recon_repo,
            retriever=fastapi_app.state.retriever,
        )

    server = MCPServer(
        "reconflow-assistant",
        instructions=(
            "Read-only MCP tools for ReconFlow invoice & payment reconciliation, "
            "plus live previews across multiple real public government invoice/payment feeds."
        ),
    )

    # Auto-register every read-only tool currently defined on Toolbox.specs.
    for tool_name, (description, model_cls, _fn) in toolbox.specs.items():
        wrapper = _make_toolbox_wrapper(toolbox, tool_name, model_cls)
        server.add_tool(
            wrapper,
            name=tool_name,
            description=description,
            annotations=READ_ONLY_ANNOTATIONS,
        )

    @server.tool(
        description="List all live public real-data connectors available in ReconFlow.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def list_data_sources() -> list[dict[str, str]]:
        _log_tool_call("list_data_sources")
        return list_sources()

    @server.tool(
        description=(
            "Fetch a live read-only preview of real public invoices/payments from one source: "
            "nyc_hpd, montgomery_md, college_station_tx, or cook_county_il."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def preview_data_source(source: str = "nyc_hpd", limit: int = 10) -> dict[str, Any]:
        _log_tool_call("preview_data_source")
        return preview_source(source_id=source, limit=limit)

    @server.tool(
        description="Fetch a live read-only preview of real NYC Open Data HPD OMO invoices & mismatches.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    def preview_nyc_invoices(limit: int = 10) -> dict[str, Any]:
        _log_tool_call("preview_nyc_invoices")
        return preview_source(source_id="nyc_hpd", limit=limit)

    return server


def main() -> None:
    _redirect_logs_to_stderr()
    from app.main import app as fastapi_app

    _redirect_logs_to_stderr()
    build_mcp_server(fastapi_app).run()


if __name__ == "__main__":
    main()
