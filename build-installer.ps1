# Builds the one-click installer for other PCs:  dist\Arknights-Auto-Daily-Setup-<VERSION>.exe
#   .\build-installer.ps1
#
# Packs the app's files as they are in this folder (committed + new, but nothing git ignores),
# so your own settings, PIN, base plan, logs and downloaded tools are never included.
# Needs Inno Setup in tools\innosetup (portable copy).
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
Set-Location $Root

$iscc = Join-Path $Root 'tools\innosetup\ISCC.exe'
if (-not (Test-Path $iscc)) { throw "Inno Setup not found at $iscc" }
$ver = (Get-Content VERSION -Raw).Trim()

# ---- stage the files
$stage = Join-Path $Root 'tools\_installer\stage'
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
New-Item -ItemType Directory -Force $stage | Out-Null
$skip = '^(app/|tests/|installer/|\.git|CLAUDE\.md$|pytest\.ini$|build-installer\.ps1$)'
$files = git ls-files --cached --others --exclude-standard | Where-Object { $_ -notmatch $skip } | Sort-Object -Unique
$n = 0
foreach ($f in $files) {
    $src = Join-Path $Root $f
    if (-not (Test-Path -LiteralPath $src -PathType Leaf)) { continue }    # deleted, not committed yet
    $dst = Join-Path $stage $f
    New-Item -ItemType Directory -Force (Split-Path $dst) | Out-Null
    Copy-Item -LiteralPath $src $dst
    $n++
}
Copy-Item (Join-Path $Root 'installer\uninstall-cleanup.ps1') $stage
Copy-Item (Join-Path $Root 'installer\Finish-setup.bat') $stage
# where the app's Update button looks: this repo's GitHub remote
$url = git remote get-url origin
if ($url -match 'github\.com[:/]+([^/]+/[^/]+?)(\.git)?/?$') {
    Set-Content (Join-Path $stage 'UPDATE_REPO') $Matches[1] -NoNewline -Encoding ascii
    Write-Host "Updates from: $($Matches[1])"
} else { Write-Warning "No GitHub remote - the Update button won't know where to look." }

# never ship personal files, even if something above went wrong
$bad = Get-ChildItem $stage -Recurse -File | Where-Object {
    $rel = $_.FullName.Substring($stage.Length)          # e.g. \config\server.toml
    $rel -match '^\\(\.venv|tools\\(?!\.gitkeep$))' -or
    ($rel -match '^\\config\\' -and $_.Name -like '*.toml' -and $_.Name -notlike '*.example.toml' -and $_.Name -ne 'daily.toml') -or
    ($rel -match '^\\(data|logs)\\' -and $_.Name -ne '.gitkeep')
}
if ($bad) { throw "Personal files ended up in the installer: $($bad.FullName -join ', ')" }
Write-Host "Staged $n files."

# ---- compile
$out = Join-Path $Root 'dist'
& $iscc /Q "/DAppVersion=$ver" "/DStage=$stage" "/DOutDir=$out" (Join-Path $Root 'installer\ArknightsAutoDaily.iss')
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed (exit $LASTEXITCODE)" }
Remove-Item -Recurse -Force (Join-Path $Root 'tools\_installer')
$exe = Get-Item (Join-Path $out "Arknights-Auto-Daily-Setup-$ver.exe")
Write-Host ("Built {0} ({1:N1} MB)" -f $exe.FullName, ($exe.Length / 1MB)) -ForegroundColor Green
