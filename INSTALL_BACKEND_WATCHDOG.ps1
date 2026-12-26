param()

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$watchdog = Join-Path $root "watchdog_backend.ps1"
$launcher = Join-Path $root "run_hidden.vbs"

$action = New-ScheduledTaskAction `
  -Execute "wscript.exe" `
  -Argument "//nologo `"$launcher`" `"$watchdog`""

$trigger = New-ScheduledTaskTrigger `
  -Once -At (Get-Date).AddMinutes(1) `
  -RepetitionInterval (New-TimeSpan -Minutes 2) `
  -RepetitionDuration (New-TimeSpan -Days 3650)

$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -Hidden `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 5)

Register-ScheduledTask `
  -TaskName "PrimeGenerationAssistantBackendWatchdog" `
  -Action $action `
  -Trigger $trigger `
  -Settings $settings `
  -Force | Out-Null

Write-Host "Backend watchdog task installed: PrimeGenerationAssistantBackendWatchdog (every 2 minutes, hidden)."
