param()
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$task = "PrimeGenerationAssistantBot"
$script = Join-Path $root "start_bot.ps1"
$launcher = Join-Path $root "run_hidden.vbs"
$action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "//nologo `"$launcher`" `"$script`" -DelaySeconds 20"
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -Hidden -ExecutionTimeLimit (New-TimeSpan -Days 3650) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Settings $settings -Description "Auto-start Prime Generation Assistant Discord bot at Windows logon" -Force | Out-Null
Write-Host "Auto-start installed (hidden)."
Write-Host "Task name: $task"
Write-Host "Trigger: At logon ($env:USERNAME), 20s delay"
