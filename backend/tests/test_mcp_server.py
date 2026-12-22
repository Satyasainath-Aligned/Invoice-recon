"""Tests for ReconFlow's shared stdio and authenticated Streamable HTTP MCP servers."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from pydantic import BaseModel

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

os.environ["MCP_DISABLE_AUTO_APP"] = "true"

from app.core.ml_bridge import ensure_ml_on_path  # noqa: E402
from app.core.security import create_access_token  # noqa: E402
from mcp_http_server import create_mcp_http_app  # noqa: E402
from mcp_server import build_mcp_server  # noqa: E402

ensure_ml_on_path()
from recon_ml.llm.tools import Toolbox  # noqa: E402


def _seed_invoice(client: TestClient) -> None:
    client.app.state.invoice_repo.create(
        {
            "invoice_id": "INV-950001",
            "vendor": "Acme MCP Test",
            "amount": 1234.5,
            "due_date": date(2027, 1, 15),
            "status": "open",
        }
    )


def _mcp_rpc(client: TestClient, method: str, params: dict | None = None, token: str | None = None):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    return client.post("/mcp", json=payload, headers=headers)


def test_build_mcp_server_lists_readonly_tools_and_autodiscovers_new_toolbox_tool(client: TestClient):
    _seed_invoice(client)
    toolbox = Toolbox(client.app.state.invoice_repo, client.app.state.recon_repo, client.app.state.retriever)

    # Simulate Member 2 registering a brand-new read-only tool on Toolbox.
    class SampleArgs(BaseModel):
        tag: str = "all"

    toolbox.specs["sample_future_tool"] = (
        "Future read-only summary tool.",
        SampleArgs,
        lambda args: {"tag": args.tag, "ok": True},
    )

    server = build_mcp_server(client.app, toolbox=toolbox)
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}

    for expected in (
        "count_invoices_by_status",
        "get_invoice",
        "list_open_exceptions",
        "dashboard_summary",
        "search_docs",
        "list_data_sources",
        "preview_data_source",
        "preview_nyc_invoices",
        "sample_future_tool",
    ):
        assert expected in names

    assert all(t.annotations is not None and t.annotations.read_only_hint is True for t in tools)
    assert all(t.annotations is not None and t.annotations.destructive_hint is False for t in tools)

    call_res = asyncio.run(server.call_tool("get_invoice", {"invoice_id": "INV-950001"}))
    raw_text = call_res[0][0].text if isinstance(call_res, tuple) else call_res.content[0].text
    data = json.loads(raw_text)
    assert data["found"] is True and data["vendor"] == "Acme MCP Test"

    future_res = asyncio.run(server.call_tool("sample_future_tool", {"tag": "aging"}))
    future_text = future_res[0][0].text if isinstance(future_res, tuple) else future_res.content[0].text
    assert json.loads(future_text) == {"tag": "aging", "ok": True}


def test_mcp_http_auth_enforcement_live_call_and_safe_logging(
    client: TestClient,
    seeded_tokens: dict[str, dict[str, str]],
    caplog,
):
    del seeded_tokens
    _seed_invoice(client)
    viewer = client.app.state.user_repo.get_by_username("viewer")
    assert viewer is not None
    valid_token, _ = create_access_token(viewer, expires_minutes=15)
    expired_token, _ = create_access_token(viewer, expires_minutes=-5)

    http_app = create_mcp_http_app(client.app)
    with TestClient(http_app, base_url="http://127.0.0.1:8010") as mcp_client:
        # Health endpoint stays public.
        h = mcp_client.get("/health")
        assert h.status_code == 200 and h.json()["mode"] == "read-only"

        # Missing, malformed, and expired tokens are rejected with 401.
        assert _mcp_rpc(mcp_client, "tools/list").status_code == 401
        assert _mcp_rpc(mcp_client, "tools/list", token="not-a-jwt").status_code == 401
        assert _mcp_rpc(mcp_client, "tools/list", token=expired_token).status_code == 401

        # Valid viewer token can list and invoke read-only tools.
        with caplog.at_level(logging.INFO):
            list_resp = _mcp_rpc(mcp_client, "tools/list", token=valid_token)
            assert list_resp.status_code == 200
            tool_names = {t["name"] for t in list_resp.json()["result"]["tools"]}
            assert "dashboard_summary" in tool_names and "list_data_sources" in tool_names

            call_resp = _mcp_rpc(
                mcp_client,
                "tools/call",
                {"name": "count_invoices_by_status", "arguments": {"status": "open"}},
                token=valid_token,
            )
            assert call_resp.status_code == 200
            content = call_resp.json()["result"]["content"][0]["text"]
            assert json.loads(content) == {"status": "open", "count": 1}

        # Never log raw JWT token.
        logged = "\n".join(r.getMessage() for r in caplog.records)
        assert valid_token not in logged
        assert any(getattr(r, "mcp_user", None) == "viewer" for r in caplog.records)
        assert any(getattr(r, "mcp_role", None) == "viewer" for r in caplog.records)

        # Deactivating the user invalidates subsequent MCP requests immediately.
        client.app.state.user_repo.update_status(viewer["user_id"], False)
        assert _mcp_rpc(mcp_client, "tools/list", token=valid_token).status_code == 401
        client.app.state.user_repo.update_status(viewer["user_id"], True)
