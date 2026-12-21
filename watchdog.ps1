param()

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$logs = Join-Path $root "logs"
if (!(Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }
$startupLog = Join-Path $logs "startup.log"

function Write-Log($msg) {
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  "[$ts] [watchdog] $msg" | Out-File -FilePath $startupLog -Append -Encoding utf8
}

$needle = [regex]::Escape($root)
$alive = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
  Where-Object { $_.CommandLine -match $needle -and $_.CommandLine -match 'main\.py' })

if ($alive.Count -gt 0) { exit 0 }

Write-Log "Bot process not found. Restarting..."
& (Join-Path $root "start_bot.ps1")
if ($LASTEXITCODE -eq 0) {
  Write-Log "Bot restarted by watchdog."
} else {
  Write-Log "Watchdog restart failed. Check logs\startup.log"
}
exit 0
