# One-step setup. Double-click Install.bat (it runs this), or:
#   powershell -ExecutionPolicy Bypass -File .\setup.ps1
#
# Everything is downloaded INTO this folder (put the folder on a drive with ~2 GB free).
# Safe to re-run: skips what's already there. Options:
#   -Shortcuts yes|no|ask  desktop shortcuts. Default: ask
#   -NoStart             don't open the control panel at the end
#   -Force               re-download tools
#   -PauseOnError        keep the window open on an error (the installer uses this)
param(
    [ValidateSet('yes', 'no', 'ask')][string]$Shortcuts = 'ask',
    [switch]$NoStart,
    [switch]$Force,
    [switch]$PauseOnError
)
trap {
    Write-Host "`n  Setup stopped: $_" -ForegroundColor Red
    if ($PauseOnError) { Read-Host '  Press Enter to close' | Out-Null }
    exit 1
}

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # makes downloads much faster
$Root = $PSScriptRoot
Set-Location $Root
$Host.UI.RawUI.WindowTitle = 'Arknights Auto Daily - setup'

function Write-Step($n, $msg) { Write-Host "`n[$n/8] $msg" -ForegroundColor Cyan }
function Write-Ok($msg) { Write-Host "      $msg" -ForegroundColor Green }
function Write-Note($msg) { Write-Host "      $msg" -ForegroundColor DarkGray }
function Write-Warn($msg) { Write-Host "      $msg" -ForegroundColor Yellow }
function Ask($question, $answer) {
    if ($answer -ne 'ask') { return $answer -eq 'yes' }
    $r = Read-Host "      $question [Y/n]"
    return ($r -eq '' -or $r -match '^(y|yes)$')
}
# Native tools write progress to stderr; don't let PowerShell treat that as an error.
function Invoke-Native([scriptblock]$cmd, $what) {
    $ErrorActionPreference = 'Continue'
    & $cmd 2>&1 | ForEach-Object { Write-Note "$_" }
    if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" }
}

function Get-LatestAsset($repo, $pattern) {
    $rel = Invoke-RestMethod "https://api.github.com/repos/$repo/releases/latest" -Headers @{ 'User-Agent' = 'ak-auto-daily-setup' }
    $asset = $rel.assets | Where-Object { $_.name -match $pattern } | Select-Object -First 1
    if (-not $asset) { throw "No download matching '$pattern' in $repo $($rel.tag_name)" }
    [pscustomobject]@{ Tag = $rel.tag_name; Name = $asset.name; Url = $asset.browser_download_url; Size = $asset.size }
}

function Install-Zip($asset, $dest) {
    $tmp = Join-Path $Root "tools\_download"
    New-Item -ItemType Directory -Force $tmp | Out-Null
    $zip = Join-Path $tmp $asset.Name
    Write-Note ("downloading {0} ({1:N1} MB)" -f $asset.Name, ($asset.Size / 1MB))
    Invoke-WebRequest $asset.Url -OutFile $zip -UseBasicParsing
    $extract = Join-Path $tmp ([IO.Path]::GetFileNameWithoutExtension($asset.Name))
    if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
    Expand-Archive $zip -DestinationPath $extract
    $inner = Get-ChildItem $extract
    if ($inner.Count -eq 1 -and $inner[0].PSIsContainer) { $extract = $inner[0].FullName }
    if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
    New-Item -ItemType Directory -Force $dest | Out-Null
    Copy-Item "$extract\*" $dest -Recurse -Force
    Remove-Item -Recurse -Force $tmp
}

Write-Host ""
Write-Host "  Arknights Auto Daily - setup" -ForegroundColor White
Write-Host "  Installing into: $Root" -ForegroundColor DarkGray
if (-not [Environment]::Is64BitOperatingSystem) { throw "64-bit Windows is required." }

# Files downloaded as a ZIP are marked "from the internet"; unmark ours so scripts run.
Get-ChildItem $Root -Recurse -File -Include *.ps1, *.bat, *.py -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch '\\(tools|\.venv)\\' } | Unblock-File -ErrorAction SilentlyContinue
. "$Root\env.ps1"

# ---------------------------------------------------------------- 1. Visual C++ runtime
Write-Step 1 "Microsoft Visual C++ runtime (MAA needs it)"
$vc = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
if ($vc -and $vc.Installed -eq 1) {
    Write-Ok "already installed ($($vc.Version))"
} else {
    Write-Warn "not installed - downloading it from Microsoft (about 25 MB)."
    Write-Warn "Windows will ask for permission to install it. Click Yes."
    $tmp = Join-Path $Root 'tools\_download'; New-Item -ItemType Directory -Force $tmp | Out-Null
    Invoke-WebRequest 'https://aka.ms/vs/17/release/vc_redist.x64.exe' -OutFile "$tmp\vc_redist.x64.exe" -UseBasicParsing
    $p = Start-Process "$tmp\vc_redist.x64.exe" -ArgumentList '/install', '/passive', '/norestart' -Verb RunAs -Wait -PassThru
    Remove-Item -Recurse -Force $tmp
    if ($p.ExitCode -notin 0, 1638, 3010) { throw "Visual C++ runtime install failed (code $($p.ExitCode))." }
    Write-Ok "installed"
}

# The desktop app's window is a WebView2 window. Windows 11 has the runtime built in; some
# Windows 10 PCs don't (the app window would just not open). Get it from Microsoft if missing.
$wv2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'
$wv2 = @("HKLM:\SOFTWARE\WOW6432Node\$($wv2Key.Substring(9))", "HKLM:\$wv2Key", "HKCU:\$wv2Key") |
    ForEach-Object { (Get-ItemProperty $_ -ErrorAction SilentlyContinue).pv } | Where-Object { $_ -and $_ -ne '0.0.0.0' } |
    Select-Object -First 1
if ($wv2) {
    Write-Ok "WebView2 runtime (for the app window): $wv2"
} else {
    Write-Warn "WebView2 runtime (needed for the app window) is missing - getting it from Microsoft (about 2 MB)."
    Write-Warn "If Windows asks for permission, click Yes."
    $tmp = Join-Path $Root 'tools\_download'; New-Item -ItemType Directory -Force $tmp | Out-Null
    try {
        Invoke-WebRequest 'https://go.microsoft.com/fwlink/p/?LinkId=2124703' -OutFile "$tmp\MicrosoftEdgeWebview2Setup.exe" -UseBasicParsing
        $p = Start-Process "$tmp\MicrosoftEdgeWebview2Setup.exe" -ArgumentList '/silent', '/install' -Wait -PassThru
        if ($p.ExitCode -eq 0) { Write-Ok "installed" }
        else { Write-Warn "WebView2 install returned $($p.ExitCode). If the app window stays blank, use Start.bat (browser) instead." }
    } catch {
        Write-Warn "Couldn't install WebView2 ($_). If the app window stays blank, use Start.bat (browser) instead."
    }
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}

# ---------------------------------------------------------------- 2. Git (for MAA's stage data updates)
Write-Step 2 "Git (MAA uses it to update stage data)"
if (Get-Command git -ErrorAction SilentlyContinue) {
    Write-Ok "found: $((Get-Command git).Source)"
} else {
    $a = Get-LatestAsset 'git-for-windows/git' '^MinGit-[\d.]+-64-bit\.zip$'
    Install-Zip $a "$Root\tools\git"
    . "$Root\env.ps1"
    Write-Ok "portable Git $($a.Tag) installed in tools\git"
}

# ---------------------------------------------------------------- 3. uv + maa-cli
Write-Step 3 "Tools: uv (portable Python) and maa-cli"
if ($Force -or -not (Test-Path "$Root\tools\uv\uv.exe")) {
    $a = Get-LatestAsset 'astral-sh/uv' '^uv-x86_64-pc-windows-msvc\.zip$'
    Install-Zip $a "$Root\tools\uv"
    Write-Ok "uv $($a.Tag)"
} else { Write-Ok "uv already installed" }
if ($Force -or -not (Test-Path "$Root\tools\maa\maa.exe")) {
    $a = Get-LatestAsset 'MaaAssistantArknights/maa-cli' '^maa_cli-v[\d.]+-x86_64-pc-windows-msvc\.zip$'
    Install-Zip $a "$Root\tools\maa"
    Write-Ok "maa-cli $($a.Tag)"
} else { Write-Ok "maa-cli already installed" }

# ---------------------------------------------------------------- 4. config files
Write-Step 4 "Settings files"
Get-ChildItem "$Root\config" -Recurse -Filter '*.example.toml' | ForEach-Object {
    $real = $_.FullName -replace '\.example\.toml$', '.toml'
    if (-not (Test-Path $real)) { Copy-Item $_.FullName $real; Write-Ok "created $($real.Substring($Root.Length + 1))" }
}

# ---------------------------------------------------------------- 5. MaaCore + resources
Write-Step 5 "MAA itself (MaaCore + game resources, ~650 MB)"
if ($Force -or -not (Test-Path "$Root\tools\maa-data\lib")) {
    Invoke-Native { maa install --batch } 'maa install'
} else { Write-Ok "already installed" }
$ErrorActionPreference = 'Continue'
maa hot-update --batch 2>&1 | Out-Null
$ErrorActionPreference = 'Stop'
Write-Ok "MAA ready: $((maa version 2>$null) -join ', ')"

# ---------------------------------------------------------------- 6. Python
Write-Step 6 "Python and the control panel"
Invoke-Native { uv python install 3.12 } 'Python install'
Invoke-Native { uv venv --python 3.12 "$Root\.venv" --allow-existing } 'venv'
Invoke-Native { uv pip install --python "$Root\.venv\Scripts\python.exe" -r "$Root\requirements.txt" } 'packages'
Write-Ok "done"

# ---------------------------------------------------------------- 7. planner data
Write-Step 7 "Planner data (game tables + drop rates, ~30 MB)"
Invoke-Native { & "$Root\.venv\Scripts\python.exe" -m addons.planner.data } 'planner data'

# ---------------------------------------------------------------- 8. emulator + shortcuts
Write-Step 8 "Emulator and shortcuts"
$emu = & "$Root\.venv\Scripts\python.exe" -c "from addons.emulator.emulators import detect; print(detect() or '')" 2>$null
switch ($emu) {
    'mumu'       { Write-Ok "found MuMu Player 12" }
    'ldplayer'   { Write-Ok "found LDPlayer 9" }
    'bluestacks' { Write-Ok "found BlueStacks 5" }
    default      { Write-Warn "No MuMu 12 / LDPlayer 9 / BlueStacks 5 found. Install one, or set type = ""manual"" in config\emulator.toml." }
}
Write-Note "Set the emulator to 1920x1080 and log in to Arknights (EN) once. The panel's Setup check will tell you if anything's off."
# Reading sanity from the game's main menu uses Windows' built-in OCR (needs an OCR language)
$ocrLangs = 0
try {
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
    $ocrLangs = @([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages).Count
} catch {}
if ($ocrLangs -gt 0) { Write-Ok "Windows text reading available (used to read sanity from the main menu)" }
else { Write-Warn "Windows has no OCR language, so sanity is only read while farming. Add one in Settings > Time & language > Language (e.g. English)." }

if (Ask "Put shortcuts on the Desktop?" $Shortcuts) {
    $shell = New-Object -ComObject WScript.Shell
    $desk = [Environment]::GetFolderPath('Desktop')
    # the desktop app if it's there, otherwise the browser version
    $exe = Join-Path $Root 'Arknights Auto Daily.exe'
    $target = if (Test-Path $exe) { $exe } else { Join-Path $Root 'Start.bat' }
    $lnk = $shell.CreateShortcut((Join-Path $desk 'Arknights Auto Daily.lnk'))
    $lnk.TargetPath = $target
    $lnk.WorkingDirectory = $Root
    $lnk.IconLocation = if (Test-Path $exe) { "$exe,0" } else { "$env:SystemRoot\System32\shell32.dll,137" }
    $lnk.Save()
    Write-Ok "Desktop shortcut: Arknights Auto Daily"
}

Write-Host "`n  All set!" -ForegroundColor Green
Write-Host "  Open it any time with the Desktop shortcut or 'Arknights Auto Daily.exe' (Start.bat = browser version)." -ForegroundColor Gray
if (-not $NoStart) {
    Write-Host "  Opening the app now..." -ForegroundColor Gray
    $exe = Join-Path $Root 'Arknights Auto Daily.exe'
    Start-Process -FilePath $(if (Test-Path $exe) { $exe } else { Join-Path $Root 'Start.bat' }) -WorkingDirectory $Root
}
