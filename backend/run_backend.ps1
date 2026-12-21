param(
  [int]$Port = 8000
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot\..
if (-not (Test-Path ".\.venv\Scripts\python.exe")) { throw "Python venv not found. Create .venv first." }
$env:PYTHONUNBUFFERED = "1"
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port $Port
