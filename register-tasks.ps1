# Registers a Windows Scheduled Task that runs the daily routine every day.
#   .\register-tasks.ps1                  # daily at 10:00, plus a 0-30 min random delay
#   .\register-tasks.ps1 -Time 21:30
#   .\register-tasks.ps1 -Remove
param(
    [string]$Time = '10:00',
    [switch]$Remove
)

$name = 'Arknights Auto Daily'
if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue
    Write-Host "Removed scheduled task '$name'."
    return
}

$script = Join-Path $PSScriptRoot 'run-daily.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Minimized -File `"$script`" -RandomDelay" `
    -WorkingDirectory $PSScriptRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 3) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
# Runs as you, only while you're logged in (the emulator needs your desktop session).
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force | Out-Null
Write-Host "Scheduled '$name' daily at $Time (+0-30 min random delay). Logs go to .\logs"
