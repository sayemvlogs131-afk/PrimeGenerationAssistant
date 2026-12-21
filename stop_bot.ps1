param()

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$logs = Join-Path $root "logs"
$pidFile = Join-Path $logs "bot.pid"
$startupLog = Join-Path $logs "startup.log"

if (!(Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }

function Write-Log($msg) {
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  "[$ts] $msg" | Out-File -FilePath $startupLog -Append -Encoding utf8
}

function Get-BotProcesses {
  $needle = [regex]::Escape($root)
  Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
    Where-Object { $_.CommandLine -match $needle -and $_.CommandLine -match 'main\.py' }
}

$killIds = @()

# 1) PID recorded by the starter
if (Test-Path $pidFile) {
  $oldPid = Get-Content $pidFile | Select-Object -First 1
  if ($oldPid) { $killIds += [int]$oldPid }
  Remove-Item $pidFile -Force
}

# 2) Every other instance belonging to this project (fixes duplicates)
foreach ($p in Get-BotProcesses) { $killIds += [int]$p.ProcessId }
$killIds = $killIds | Sort-Object -Unique

foreach ($id in $killIds) {
  Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
  Write-Log "Stopped bot process PID $id."
}

Start-Sleep -Milliseconds 800

$remaining = @(Get-BotProcesses)
foreach ($p in $remaining) {
  Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
  Write-Log "Force-stopped remaining bot process PID $($p.ProcessId)."
}

if ($remaining.Count -gt 0 -and @(Get-BotProcesses).Count -eq 0) {
  Write-Log "All bot processes stopped."
} elseif (@(Get-BotProcesses).Count -eq 0) {
  Write-Log "Bot stopped."
}

exit 0
