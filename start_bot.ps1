param(
  [int]$DelaySeconds = 0,
  [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

if ($DelaySeconds -gt 0) { Start-Sleep -Seconds $DelaySeconds }

$logs = Join-Path $root "logs"
if (!(Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }
$pidFile = Join-Path $logs "bot.pid"
$logFile = Join-Path $logs "bot.log"
$errFile = Join-Path $logs "bot.err.log"
$startupLog = Join-Path $logs "startup.log"

function Write-Log($msg) {
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  "[$ts] $msg" | Out-File -FilePath $startupLog -Append -Encoding utf8
}

function Get-BotProcesses {
  $needle = [regex]::Escape($root)
  Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match $needle -and $_.CommandLine -match 'main\.py' }
}

# Guarantee a single instance.
$existing = @(Get-BotProcesses)
if ($existing.Count -gt 0) {
  if ($Force) {
    foreach ($p in $existing) {
      Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
      Write-Log "Stopped old bot process PID $($p.ProcessId) before restart."
    }
    Start-Sleep -Milliseconds 800
  } else {
    Write-Log "Bot already running (PID $($existing[0].ProcessId)). Start skipped."
    exit 0
  }
}

$python = Join-Path $root ".venv\Scripts\python.exe"
if (!(Test-Path $python)) {
  Write-Log "Creating virtual environment..."
  & python -m venv ".venv"
  if ($LASTEXITCODE -ne 0) { Write-Log "ERROR: Failed to create venv (Python not found?)."; exit 1 }
}

$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
Write-Log "Checking dependencies..."
& $python -m pip install -r (Join-Path $root "requirements.txt") --disable-pip-version-check >> $startupLog 2>&1
if ($LASTEXITCODE -ne 0) { Write-Log "ERROR: pip install failed. See logs\startup.log"; exit 1 }

Write-Log "Starting bot..."
$proc = Start-Process -FilePath $python -ArgumentList "`"$($root)\main.py`"" -WorkingDirectory $root -WindowStyle Hidden -PassThru -RedirectStandardOutput $logFile -RedirectStandardError $errFile
$proc.Id | Set-Content -Path $pidFile -Encoding ascii
Write-Log "Bot started (PID $($proc.Id))."

Start-Sleep -Seconds 4
$alive = Get-Process -Id $proc.Id -ErrorAction SilentlyContinue
if (!$alive) {
  Write-Log "ERROR: Bot process exited immediately. Check logs\bot.err.log"
  exit 1
}
exit 0
