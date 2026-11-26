# Runs the daily routine once:
#   [ADD-ON] start MuMu if needed  ->  [MAA] update resources  ->  [MAA] daily tasks  ->  [ADD-ON] optional shutdown
#
#   .\run-daily.ps1                 # run now
#   .\run-daily.ps1 -RandomDelay    # wait 0-30 min first (used by the scheduled task)
#   .\run-daily.ps1 -Task daily     # any task file name in config\maa\tasks
param(
    [switch]$RandomDelay,
    [string]$Task = 'daily',
    [int]$MaxDelayMinutes = 30
)

# 'Continue': in Windows PowerShell 5.1, a native program writing to stderr (which the
# launcher and maa-cli do for normal progress) would otherwise abort the script.
# Failures are detected through $LASTEXITCODE instead.
$ErrorActionPreference = 'Continue'
. "$PSScriptRoot\env.ps1"
Set-Location $PSScriptRoot

$stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$log = Join-Path $PSScriptRoot "logs\$Task-$stamp.log"
function Write-Log($msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'HH:mm:ss'), $msg
    Write-Host $line
    Add-Content -Path $log -Value $line -Encoding utf8
}

$py = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw "Python venv missing - run .\setup.ps1 first." }

try {
    if ($RandomDelay) {
        $wait = Get-Random -Minimum 0 -Maximum ($MaxDelayMinutes * 60)
        Write-Log ("Random start delay: {0:N1} min" -f ($wait / 60))
        Start-Sleep -Seconds $wait
    }

    Write-Log '[ADD-ON] Making sure MuMu Player is running...'
    $out = & $py -m addons.emulator.mumu ensure 2>&1
    $out | ForEach-Object { Write-Log "  $_" }
    if ($LASTEXITCODE -ne 0) { throw "Emulator did not start." }

    Write-Log '[MAA] Updating stage/resource data (maa hot-update)...'
    & maa hot-update --batch 2>&1 | ForEach-Object { Write-Log "  $_" }
    if ($LASTEXITCODE -ne 0) { Write-Log '  hot-update failed - continuing with cached resources' }

    Write-Log "[MAA] Running task '$Task'..."
    # maa-cli writes progress to stderr; merge it so it lands in our log
    & maa run $Task --batch -v 2>&1 | ForEach-Object { Write-Log "  $_" }
    $code = $LASTEXITCODE
    Write-Log "[MAA] Finished with exit code $code"

    $cfg = Get-Content config\emulator.toml -ErrorAction SilentlyContinue | Out-String
    if ($cfg -match '(?m)^\s*shutdown_after_daily\s*=\s*true') {
        & $py -m addons.emulator.mumu shutdown 2>&1 | ForEach-Object { Write-Log "  $_" }
    }
    exit $code
}
catch {
    Write-Log "ERROR: $_"
    exit 1
}
