param(
  [int]$Port = 8000
)

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$logs = Join-Path $root "logs"
if (!(Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }
$startupLog = Join-Path $logs "startup.log"

function Write-Log($msg) {
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  "[$ts] [backend-watchdog] $msg" | Out-File -FilePath $startupLog -Append -Encoding utf8
}

$needle = [regex]::Escape($root)
$alive = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
  Where-Object { $_.CommandLine -match $needle -and $_.CommandLine -match 'uvicorn' -and $_.CommandLine -match 'backend\.main:app' })

if ($alive.Count -eq 0) {
  Write-Log "Backend process not found. Restarting..."
  & (Join-Path $root "start_backend.ps1") -Port $Port
  if ($LASTEXITCODE -eq 0) { Write-Log "Backend restarted by watchdog." } else { Write-Log "Backend watchdog restart failed. Check logs\startup.log" }
  exit 0
}

$newest = $alive | Sort-Object CreationDate | Select-Object -Last 1
$ageSeconds = 0
if ($newest -and $newest.CreationDate) {
  $ageSeconds = ((Get-Date) - $newest.CreationDate).TotalSeconds
}
if ($ageSeconds -lt 180) { exit 0 }

function Test-BackendHealth {
  try {
    $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 10 -ErrorAction Stop
    return [bool]$h.ok
  } catch {
    return $false
  }
}

if (Test-BackendHealth) { exit 0 }
Start-Sleep -Seconds 10
if (Test-BackendHealth) { exit 0 }

Write-Log "Backend process alive but health check failed. Restarting..."
& (Join-Path $root "stop_backend.ps1")
& (Join-Path $root "start_backend.ps1") -Port $Port
if ($LASTEXITCODE -eq 0) { Write-Log "Backend restarted by watchdog (failed health check)." } else { Write-Log "Backend watchdog restart failed after failed health check." }
exit 0
