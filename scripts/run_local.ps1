# GoldAI personal release launcher (Windows PowerShell)
# Usage: powershell -ExecutionPolicy Bypass -File .\scripts\run_local.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Python virtual environment not found at .venv. Follow the README setup steps first."
}

if (-not (Test-Path "frontend\dist\index.html")) {
    Write-Host "Building the frontend production bundle..."
    Push-Location frontend
    try {
        npm install
        npm run build
    } finally {
        Pop-Location
    }
}

Write-Host "Starting GoldAI at http://127.0.0.1:8000 ..."
& $python -m uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000
