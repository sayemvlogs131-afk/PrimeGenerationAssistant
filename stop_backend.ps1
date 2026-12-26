param()

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$logs = Join-Path $root "logs"
$pidFile = Join-Path $logs "backend.pid"
$startupLog = Join-Path $logs "startup.log"

if (!(Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }

function Write-Log($msg) {
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  "[$ts] [backend] $msg" | Out-File -FilePath $startupLog -Append -Encoding utf8
}

function Get-BackendProcesses {
  $needle = [regex]::Escape($root)
  Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match $needle -and $_.CommandLine -match 'uvicorn' -and $_.CommandLine -match 'backend\.main:app' }
}

$killIds = @()
if (Test-Path $pidFile) {
  $oldPid = Get-Content $pidFile | Select-Object -First 1
  if ($oldPid) { $killIds += [int]$oldPid }
  Remove-Item $pidFile -Force
}
foreach ($p in Get-BackendProcesses) { $killIds += [int]$p.ProcessId }
$killIds = $killIds | Sort-Object -Unique
foreach ($id in $killIds) {
  Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
  Write-Log "Stopped backend process PID $id."
}
Start-Sleep -Milliseconds 800
foreach ($p in @(Get-BackendProcesses)) {
  Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
  Write-Log "Force-stopped remaining backend process PID $($p.ProcessId)."
}
exit 0
