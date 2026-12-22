"""Remote Streamable HTTP MCP server secured with ReconFlow Bearer JWT authentication.

Run standalone from `backend/`:
    uv run python mcp_http_server.py

Or with uvicorn:
    uv run uvicorn mcp_http_server:app --host 127.0.0.1 --port 8010

Environment variables:
    MCP_HOST (default: 127.0.0.1)
    MCP_PORT (default: 8010)
    MCP_ALLOW_ANY_HOST (default: false; set true behind a reverse proxy)
"""
from __future__ import annotations

import json
import logging
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parent
if str(BACKEND_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT / "src"))

from fastapi import FastAPI, HTTPException  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402
from starlette.types import ASGIApp, Receive, Scope, Send  # noqa: E402

from app.core.security import decode_access_token  # noqa: E402
from mcp_server import MCP_CALLER, build_mcp_server  # noqa: E402

logger = logging.getLogger("app.mcp.http")


async def _send_json_error(send: Send, status_code: int, message: str) -> None:
    body = json.dumps({"error": {"code": "UNAUTHORIZED", "message": message, "details": []}}).encode("utf-8")
    headers = [
        (b"content-type", b"application/json"),
        (b"www-authenticate", b"Bearer"),
        (b"content-length", str(len(body)).encode("ascii")),
    ]
    await send({"type": "http.response.start", "status": status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class BearerJWTAuthMiddleware:
    """Pure ASGI Bearer JWT middleware (safe for streaming/SSE MCP responses)."""

    def __init__(self, app: ASGIApp, user_repo: Any, protected_prefix: str = "/mcp"):
        self.app = app
        self.user_repo = user_repo
        self.protected_prefix = protected_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if not (path == self.protected_prefix or path.startswith(self.protected_prefix + "/")):
            await self.app(scope, receive, send)
            return

        raw_headers = dict(scope.get("headers", []))
        auth_header = raw_headers.get(b"authorization", b"").decode("latin-1").strip()
        if not auth_header.lower().startswith("bearer "):
            await _send_json_error(send, 401, "Missing Bearer token")
            return

        token = auth_header[7:].strip()
        if not token:
            await _send_json_error(send, 401, "Missing Bearer token")
            return

        try:
            claims = decode_access_token(token)
            user_id = int(claims["sub"])
        except (HTTPException, KeyError, TypeError, ValueError):
            await _send_json_error(send, 401, "Invalid or expired token")
            return

        user = self.user_repo.get_by_id(user_id)
        if user is None or not user.get("is_active"):
            await _send_json_error(send, 401, "User account is inactive or missing")
            return

        caller = {"username": str(user["username"]), "role": str(user["role"])}
        ctx_token = MCP_CALLER.set(caller)
        logger.info(
            "MCP HTTP request authenticated",
            extra={"mcp_user": caller["username"], "mcp_role": caller["role"], "path": path},
        )
        try:
            await self.app(scope, receive, send)
        finally:
            MCP_CALLER.reset(ctx_token)


def create_mcp_http_app(fastapi_app: Any | None = None, toolbox: Any | None = None) -> FastAPI:
    """Build the authenticated Streamable HTTP MCP ASGI application."""
    if fastapi_app is None:
        from app.main import app as default_app

        fastapi_app = default_app

    host = os.environ.get("MCP_HOST", "127.0.0.1")
    allow_any_host = os.environ.get("MCP_ALLOW_ANY_HOST", "false").strip().lower() in {"1", "true", "yes"}
    transport_security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=False) if allow_any_host else None
    )

    mcp = build_mcp_server(fastapi_app=fastapi_app, toolbox=toolbox)
    mcp_starlette_app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        host=host,
        transport_security=transport_security,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with mcp.session_manager.run():
            yield

    http_app = FastAPI(
        title="ReconFlow Read-Only MCP Server",
        version="1.0.0",
        lifespan=lifespan,
    )

    @http_app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "reconflow-mcp", "mode": "read-only"}

    http_app.add_middleware(
        BearerJWTAuthMiddleware,
        user_repo=fastapi_app.state.user_repo,
        protected_prefix="/mcp",
    )
    http_app.mount("/", mcp_starlette_app)
    return http_app


def _lazy_default_app() -> FastAPI:
    return create_mcp_http_app()


def main() -> None:
    import uvicorn

    host = os.environ.get("MCP_HOST", "127.0.0.1")
    port = int(os.environ.get("MCP_PORT", "8010"))
    uvicorn.run(create_mcp_http_app(), host=host, port=port)


if __name__ == "__main__":
    main()
else:
    # Support `uvicorn mcp_http_server:app --port 8010` cleanly without blocking tests that import create_mcp_http_app.
    if os.environ.get("MCP_DISABLE_AUTO_APP", "").lower() not in {"1", "true"}:
        app = _lazy_default_app()
