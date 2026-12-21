param(
  [string]$Message = "Update bot"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

Write-Host "== 1/3 Committing and pushing =="
git add -A
$pending = git status --porcelain
if ($pending) {
  git commit -m $Message
  if ($LASTEXITCODE -ne 0) { throw "Git commit failed." }
} else {
  Write-Host "No file changes; skipping commit."
}

git push origin main
if ($LASTEXITCODE -ne 0) { throw "Git push failed." }

$hash = git rev-parse --short HEAD
Write-Host "GitHub updated at $hash"

Write-Host "== 2/3 Stopping bot =="
& (Join-Path $root "stop_bot.ps1")

Write-Host "== 3/3 Starting bot (background) =="
& (Join-Path $root "start_bot.ps1")
if ($LASTEXITCODE -ne 0) { throw "Bot restart failed. Check logs\startup.log" }

$pidFile = Join-Path $root "logs\bot.pid"
$botPid = if (Test-Path $pidFile) { (Get-Content $pidFile | Select-Object -First 1) } else { "?" }
Write-Host "Update applied. Bot PID: $botPid"
Write-Host "Recent bot output:"
if (Test-Path (Join-Path $root "logs\bot.err.log")) {
  Get-Content (Join-Path $root "logs\bot.err.log") -Tail 8
}
