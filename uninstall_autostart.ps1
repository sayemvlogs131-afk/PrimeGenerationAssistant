param()
$ErrorActionPreference = "SilentlyContinue"
$task = "PrimeGenerationAssistantBot"
Unregister-ScheduledTask -TaskName $task -Confirm:$false
Write-Host "Auto-start removed (if it existed): $task"
