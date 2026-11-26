# Sourced by every script:  . "$PSScriptRoot\env.ps1"
# Points every tool's install, cache and data folder at this project (D: drive),
# so nothing large is written to C:.

$Root = $PSScriptRoot
$env:AK_ROOT = $Root

# --- Python via uv (portable, lives in .\tools) ---
$env:UV_INSTALL_DIR         = "$Root\tools\uv"
$env:UV_PYTHON_INSTALL_DIR  = "$Root\tools\python"
$env:UV_PYTHON_BIN_DIR      = "$Root\tools\python-bin"   # stops uv putting python.exe shims in C:\Users\...\.local\bin
$env:UV_NO_MODIFY_PATH      = "1"
$env:UV_CACHE_DIR           = "$Root\tools\uv-cache"
$env:UV_TOOL_DIR            = "$Root\tools\uv-tools"
$env:UV_PROJECT_ENVIRONMENT = "$Root\.venv"
$env:UV_PYTHON_PREFERENCE   = "only-managed"   # never use the system Python on C:
$env:PIP_CACHE_DIR          = "$Root\tools\pip-cache"

# --- Desktop app build tools (only needed to rebuild the app; see README "Building the app") ---
$env:RUSTUP_HOME      = "$Root\tools\rust\rustup"
$env:CARGO_HOME       = "$Root\tools\rust\cargo"
$env:npm_config_cache = "$Root\tools\npm-cache"
if (Test-Path "$Root\tools\rust\cargo\bin") { $env:PATH = "$Root\tools\rust\cargo\bin;$env:PATH" }

# --- MAA (maa-cli) ---
$env:MAA_CONFIG_DIR = "$Root\config\maa"          # our task/profile files (committed)
$env:MAA_DATA_DIR   = "$Root\tools\maa-data"       # MaaCore library + resources (downloaded)
$env:MAA_CACHE_DIR  = "$Root\tools\maa-cache"
$env:MAA_STATE_DIR  = "$Root\tools\maa-state"      # MaaCore debug logs

# --- PATH: our tools first ---
$env:PATH = "$Root\tools\uv;$Root\tools\maa;$Root\.venv\Scripts;$env:PATH"
# Portable Git (only downloaded by setup.ps1 if Git isn't installed; maa hot-update needs it)
if (Test-Path "$Root\tools\git\cmd\git.exe") { $env:PATH = "$Root\tools\git\cmd;$env:PATH" }
