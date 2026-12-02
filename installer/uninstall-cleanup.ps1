# Run by the uninstaller (copied into the install folder): stops everything running from this
# folder (desktop app, panel server, MAA) and removes the app's scheduled tasks, so the files
# can be deleted. MuMu itself is left alone.
$Root = $PSScriptRoot
Get-CimInstance Win32_Process | Where-Object {
    $_.ProcessId -ne $PID -and $_.Name -notlike 'unins*' -and $_.Name -notlike '*.tmp' -and (
        ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($Root, [StringComparison]::OrdinalIgnoreCase)) -or
        ($_.CommandLine -and $_.CommandLine.IndexOf($Root, [StringComparison]::OrdinalIgnoreCase) -ge 0))
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

foreach ($t in 'Arknights Auto Daily - wake for base shift', 'Arknights Auto Daily') {
    Unregister-ScheduledTask -TaskName $t -Confirm:$false -ErrorAction SilentlyContinue
}
Start-Sleep -Seconds 2
