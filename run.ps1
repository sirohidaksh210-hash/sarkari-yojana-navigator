# run.ps1 — always uses the venv python, regardless of which python is on PATH
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$VenvPython = Join-Path $ScriptDir "venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "ERROR: venv not found. Run this first:" -ForegroundColor Red
    Write-Host "  python -m venv venv" -ForegroundColor Yellow
    Write-Host "  .\venv\Scripts\python.exe -m pip install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}

if (-not (Test-Path (Join-Path $ScriptDir ".env"))) {
    Write-Host "ERROR: .env file not found. Copy and fill it:" -ForegroundColor Red
    Write-Host "  Copy-Item .env.example .env" -ForegroundColor Yellow
    Write-Host "  Then edit .env with your IBM_API_KEY and WXO_INSTANCE_URL" -ForegroundColor Yellow
    exit 1
}

Write-Host "Starting Sarkari Yojana Navigator..." -ForegroundColor Cyan
Write-Host "Open: http://localhost:8000" -ForegroundColor Green
& $VenvPython (Join-Path $ScriptDir "app.py")
