$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Project virtualenv not found at $Python. Create .venv and install requirements first."
}

Write-Host "`n=== اختبار RiskMonitor ===" -ForegroundColor Cyan
& $Python (Join-Path $ProjectRoot "test_risk_monitor.py")
if ($LASTEXITCODE -ne 0) { throw "RiskMonitor tests failed ($LASTEXITCODE)." }

Write-Host "`n=== اختبار المحرك التجريبي القديم ===" -ForegroundColor Cyan
& $Python (Join-Path $ProjectRoot "test_risk_engine.py")
if ($LASTEXITCODE -ne 0) { throw "Legacy risk engine tests failed ($LASTEXITCODE)." }

Write-Host "`n=== انتهت الاختبارات المنطقية ===" -ForegroundColor Green
