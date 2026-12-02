# [ADD-ON] Starts the control panel.   (Start.bat runs this with -Open)
#   PC:    http://localhost:8000
#   Phone: http://<this PC's IP>:8000  (same Wi-Fi; shown in the panel)
# The first time, Windows Firewall asks whether Python may accept connections:
# allow it on Private networks if you want to use your phone.
param([switch]$Open)

. "$PSScriptRoot\env.ps1"
Set-Location $PSScriptRoot
if (-not (Test-Path .venv\Scripts\python.exe)) {
    Write-Host "Not installed yet - double-click Install.bat first." -ForegroundColor Yellow
    exit 1
}
if (-not (Test-Path config\server.toml)) { Copy-Item config\server.example.toml config\server.toml }

$port = 8000
$m = Select-String -Path config\server.toml -Pattern '^\s*port\s*=\s*(\d+)' | Select-Object -First 1
if ($m) { $port = [int]$m.Matches[0].Groups[1].Value }

# Already running? Just open it.
try {
    Invoke-WebRequest "http://127.0.0.1:$port/api/me" -UseBasicParsing -TimeoutSec 2 | Out-Null
    Write-Host "The control panel is already running."
    if ($Open) { Start-Process "http://localhost:$port" }
    exit 0
} catch {}

# Only ever one of these loops: a second one (e.g. the app starting it again while the panel was
# crashing) would keep starting panels that can't get the port.
$mutex = New-Object System.Threading.Mutex($false, 'Local\ArknightsAutoDailyPanelLoop')
if (-not $mutex.WaitOne(0)) {
    Write-Host "The control panel is already being started by another window."
    exit 0
}

$Host.UI.RawUI.WindowTitle = 'Arknights Auto Daily - control panel (keep open)'
# If the panel ever crashes, start it again (closing this window still stops it).
$first = $true
while ($true) {
    $args_ = @('-m', 'server.app')
    if ($Open -and $first) { $args_ += '--open' }
    $first = $false
    & .\.venv\Scripts\python.exe @args_
    if ($LASTEXITCODE -eq 0) { break }        # stopped on purpose, or another panel already runs
    if ($LASTEXITCODE -eq 75) {                  # restart after an update: no need to wait
        Start-Sleep -Seconds 1
        continue
    }
    Write-Host "The control panel stopped unexpectedly (code $LASTEXITCODE). Restarting in 5 s..." -ForegroundColor Yellow
    Add-Content -Path logs\panel.log -Value ("{0} [WARN] ADD-ON: panel crashed (code {1}), restarting" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $LASTEXITCODE)
    Start-Sleep -Seconds 5
}
