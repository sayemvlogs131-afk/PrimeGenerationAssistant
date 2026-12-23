param()

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$logs = Join-Path $root "logs"
if (!(Test-Path $logs)) { New-Item -ItemType Directory -Path $logs | Out-Null }
$startupLog = Join-Path $logs "startup.log"
$heartbeat = Join-Path $logs "bot_heartbeat.txt"

function Write-Log($msg) {
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  "[$ts] [watchdog] $msg" | Out-File -FilePath $startupLog -Append -Encoding utf8
}

$needle = [regex]::Escape($root)
$alive = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
  Where-Object { $_.CommandLine -match $needle -and $_.CommandLine -match 'main\.py' })

if ($alive.Count -eq 0) {
  Write-Log "Bot process not found. Restarting..."
  & (Join-Path $root "start_bot.ps1")
  if ($LASTEXITCODE -eq 0) {
    Write-Log "Bot restarted by watchdog."
  } else {
    Write-Log "Watchdog restart failed. Check logs\startup.log"
  }
  exit 0
}

# Process exists. Verify it is actually alive (event loop heartbeat) so a hung
# python process is restarted automatically, not just a missing one.
$newest = $alive | Sort-Object CreationDate | Select-Object -Last 1
$ageSeconds = 0
if ($newest -and $newest.CreationDate) {
  $ageSeconds = ((Get-Date) - $newest.CreationDate).TotalSeconds
}
if ($ageSeconds -lt 180) { exit 0 }

function Get-HeartbeatAge {
  if (!(Test-Path $heartbeat)) { return $null }
  return ((Get-Date) - (Get-Item $heartbeat).LastWriteTime).TotalSeconds
}

$beatAge = Get-HeartbeatAge
$staleLimit = 150
if (($null -eq $beatAge) -or ($beatAge -gt $staleLimit)) {
  # Give a grace period (e.g. right after PC sleep/resume) for the heartbeat loop to tick.
  Start-Sleep -Seconds 20
  $beatAge = Get-HeartbeatAge
  if (($null -ne $beatAge) -and ($beatAge -le $staleLimit)) { exit 0 }
  $reason = if ($null -eq $beatAge) { "heartbeat file missing" } else { "heartbeat stale for $([int]$beatAge)s" }
  Write-Log "Bot process alive but unresponsive ($reason). Restarting..."
  & (Join-Path $root "stop_bot.ps1")
  & (Join-Path $root "start_bot.ps1")
  if ($LASTEXITCODE -eq 0) {
    Write-Log "Bot restarted by watchdog (unresponsive process)."
  } else {
    Write-Log "Watchdog restart failed after unresponsive process. Check logs\startup.log"
  }
}
exit 0
