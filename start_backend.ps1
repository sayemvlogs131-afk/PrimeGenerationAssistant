param(
  [int]$Port = 8000,
  [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$logs = Join-Path $root "logs"
if (!(Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }
$pidFile = Join-Path $logs "backend.pid"
$logFile = Join-Path $logs "backend.log"
$errFile = Join-Path $logs "backend.err.log"
$startupLog = Join-Path $logs "startup.log"

function Write-Log($msg) {
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  "[$ts] [backend] $msg" | Out-File -FilePath $startupLog -Append -Encoding utf8
}

function Get-BackendProcesses {
  $needle = [regex]::Escape($root)
  Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match $needle -and $_.CommandLine -match 'uvicorn' -and $_.CommandLine -match 'backend\.main:app' }
}

$existing = @(Get-BackendProcesses)
if ($existing.Count -gt 0) {
  if ($Force) {
    foreach ($p in $existing) {
      Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
      Write-Log "Stopped old backend process PID $($p.ProcessId) before restart."
    }
    Start-Sleep -Milliseconds 800
  } else {
    Write-Log "Backend already running (PID $($existing[0].ProcessId)). Start skipped."
    exit 0
  }
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (!(Test-Path $python)) {
  Write-Log "ERROR: .venv Python not found. Create the venv and install backend/requirements.txt first."
  exit 1
}

& $python -c "import fastapi, uvicorn, httpx, itsdangerous, aiosqlite, dotenv" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Log "Backend dependencies missing; installing backend/requirements.txt..."
  & $python -m pip install -r (Join-Path $root "backend\requirements.txt") --disable-pip-version-check >> $startupLog 2>&1
  if ($LASTEXITCODE -ne 0) { Write-Log "ERROR: pip install failed. See logs\startup.log"; exit 1 }
}

if (!(Test-Path (Join-Path $root "backend\.env"))) {
  Write-Log "WARNING: backend\.env not found. Copy backend\.env.example and fill it before using PRIME CONTROL."
}

$env:PYTHONUNBUFFERED = "1"
Write-Log "Starting PRIME CONTROL backend on 127.0.0.1:$Port..."
$proc = Start-Process -FilePath $python `
  -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "$Port" `
  -WorkingDirectory $root -WindowStyle Hidden -PassThru `
  -RedirectStandardOutput $logFile -RedirectStandardError $errFile
$proc.Id | Set-Content -Path $pidFile -Encoding ascii
Write-Log "Backend started (PID $($proc.Id))."

Start-Sleep -Seconds 4
$alive = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
if (!$alive) {
  Write-Log "ERROR: Backend process exited immediately. Check logs\backend.err.log"
  exit 1
}
exit 0
