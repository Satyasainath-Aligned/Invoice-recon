# Starts the ReconFlow React frontend in one command (auto-installs node_modules if missing).
# Usage from repo root:  .\start-frontend.ps1
$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$FrontendDir = Join-Path $RepoRoot "frontend"

Set-Location $FrontendDir
if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "[ReconFlow] Installing frontend dependencies..." -ForegroundColor Cyan
    npm.cmd install
}

Write-Host "[ReconFlow] Starting UI at http://127.0.0.1:5180" -ForegroundColor Green
npm.cmd run dev
