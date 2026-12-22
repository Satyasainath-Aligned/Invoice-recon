# Starts the ReconFlow FastAPI backend in one command (auto-bootstraps .env, venv, DB migrations & users).
# Usage from repo root:  .\start-backend.ps1
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$EnvFile = Join-Path $RepoRoot ".env"
$EnvExample = Join-Path $RepoRoot ".env.example"
$BackendDir = Join-Path $RepoRoot "backend"

if (-not (Test-Path $EnvFile)) {
    Copy-Item $EnvExample $EnvFile
    $jwt = python -c "import secrets; print(secrets.token_hex(32))"
    (Get-Content $EnvFile) -replace "^JWT_SECRET=.*", "JWT_SECRET=$jwt" | Set-Content $EnvFile
    Write-Host "[ReconFlow] Created .env with a generated JWT_SECRET." -ForegroundColor Cyan
}

Set-Location $BackendDir
Write-Host "[ReconFlow] Syncing Python dependencies..." -ForegroundColor Cyan
uv sync --group dev

Write-Host "[ReconFlow] Applying database migrations..." -ForegroundColor Cyan
uv run alembic upgrade head

Write-Host "[ReconFlow] Ensuring default accounts exist (admin / clerk / viewer)..." -ForegroundColor Cyan
uv run python -m app.db.seed

Write-Host "[ReconFlow] Starting API at http://127.0.0.1:8001 (Docs: /docs)" -ForegroundColor Green
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8001
