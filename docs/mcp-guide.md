# ReconFlow MCP Server Guide (`stdio` + Streamable HTTP)

ReconFlow exposes a **strictly read-only** [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server so external AI clients (**Claude Desktop**, **Cursor**, **Antigravity**, Slack/Teams bots, or agent workflows) can safely query live reconciliation data, project documentation, and public real-data feeds.

---

## Exposed Tools (Read-Only)

Every tool registered on `Toolbox` (`ml/src/recon_ml/llm/tools.py`) is **auto-discovered** and marked `readOnlyHint=True`, `destructiveHint=False`:

- `count_invoices_by_status(status)` — live counts for `open`, `matched`, or `exception`
- `get_invoice(invoice_id)` — single invoice lookup (e.g., `INV-2538661`)
- `list_open_exceptions(category?, limit?)` — active reconciliation exceptions
- `dashboard_summary()` — live KPIs, match rate, and open exposure
- `search_docs(query, k?)` — hybrid RAG over project documentation
- `list_data_sources()` — lists all 4 live external public connectors
- `preview_data_source(source, limit?)` — live preview of `nyc_hpd`, `montgomery_md`, `college_station_tx`, or `cook_county_il`
- `preview_nyc_invoices(limit?)` — live preview of NYC Open Data (`emrz-5p35` + `mdbu-nrqn`)

*(Any future read-only tool added to `Toolbox.specs` — such as `aging_summary`, `exception_breakdown`, `vendor_summary`, or `get_model_status` — appears automatically with typed JSON schemas.)*

---

## Mode 1: Local `stdio` MCP Server (No Token Required)

Logs are redirected to `stderr` so JSON-RPC over `stdout` stays clean.

```powershell
cd backend
uv run python mcp_server.py
```

### Claude Desktop (`claude_desktop_config.json`)
```json
{
  "mcpServers": {
    "reconflow": {
      "command": "uv",
      "args": ["run", "python", "mcp_server.py"],
      "cwd": "C:/path/to/invoice-reconciliation-app/backend"
    }
  }
}
```

### Cursor (`.cursor/mcp.json`) & Antigravity
```json
{
  "mcpServers": {
    "reconflow": {
      "command": "uv",
      "args": ["run", "python", "mcp_server.py"],
      "cwd": "/absolute/path/to/invoice-reconciliation-app/backend"
    }
  }
}
```

---

## Mode 2: Remote Streamable HTTP MCP Server (Bearer JWT Auth)

Run standalone on `MCP_PORT` (default `8010`):

```powershell
cd backend
uv run python mcp_http_server.py
# Or with uvicorn:
uv run uvicorn mcp_http_server:app --host 127.0.0.1 --port 8010
```

### Environment Variables
| Variable | Default | Purpose |
| --- | --- | --- |
| `MCP_HOST` | `127.0.0.1` | Bind host (`0.0.0.0` in Docker/cloud) |
| `MCP_PORT` | `8010` | Bind port |
| `MCP_ALLOW_ANY_HOST` | `false` | Set `true` only behind a trusted reverse proxy |

### Authentication & RBAC
- Every request to **`/mcp`** requires `Authorization: Bearer <JWT>` obtained from `POST /api/v1/auth/login`.
- Tokens are validated using ReconFlow's `decode_access_token()` plus an **active user lookup** (`401` on missing, invalid, expired, or deactivated accounts).
- Every tool call logs `mcp_user` and `mcp_role` — **never** the raw JWT token.
- All roles (`viewer`, `clerk`, `admin`) may invoke read-only MCP tools; **no write or sync mutations are exposed via MCP**.
- `GET /health` remains public for liveness checks.

### Getting a Token (PowerShell)
```powershell
$resp = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8001/api/v1/auth/login" `
  -ContentType "application/json" `
  -Body '{"username_or_email":"viewer","password":"<your-password>"}'
$resp.access_token
```

### Remote HTTP Client Config (Cursor / Antigravity / MCP Clients)
Replace `<YOUR_JWT_TOKEN>` with your own token in your local client config — **never commit real tokens to Git**.

```json
{
  "mcpServers": {
    "reconflow-remote": {
      "url": "http://127.0.0.1:8010/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_JWT_TOKEN>"
      }
    }
  }
}
```
