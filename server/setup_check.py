"""[ADD-ON] "Is everything ready?" checks shown in the panel, with fixes where we can.

Each check: {id, label, ok, detail, fix?}. `ok` is True/False, or None for optional items.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from addons.emulator.emulators import get_emulator
from addons.emulator.mumu import EmulatorError, MuMu
from addons.planner import inventory
from server import auth

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "com.YoStarEN.Arknights"
NO_WINDOW = subprocess.CREATE_NO_WINDOW


def _adb(adb: str, addr: str, *args: str) -> str:
    try:
        r = subprocess.run([adb, "-s", addr, *args], capture_output=True, timeout=15,
                           creationflags=NO_WINDOW)
        return r.stdout.decode("utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def run_checks() -> dict:
    checks = []

    def add(id_, label, ok, detail="", fix=None):
        checks.append({"id": id_, "label": label, "ok": ok, "detail": detail, "fix": fix})

    # MAA
    lib = ROOT / "tools" / "maa-data" / "lib"
    add("maa", "MAA installed", lib.exists(), "" if lib.exists() else "Double-click Install.bat.")

    # Emulator
    try:
        emu = get_emulator()
        st = emu.status()
        add("emulator", f"Emulator: {emu.name}", True)
    except EmulatorError as e:
        add("emulator", "Emulator found", False,
            f"{e} Supported: MuMu Player 12, LDPlayer 9, BlueStacks 5 (or 'manual' in config\\emulator.toml).")
        emu = st = None

    if st is not None:
        if not st.android_started:
            add("running", "Emulator running", None,
                "It's off right now - that's fine, jobs start it. Press 'Open game' once to check the rest.",
                fix="startup")
        else:
            add("running", "Emulator running", True, st.adb_address)
            pk = _adb(st.adb_path, st.adb_address, "shell", "pm", "list", "packages", PACKAGE)
            has_game = PACKAGE in pk
            add("game", "Arknights (Global/EN) installed", has_game,
                "" if has_game else "Install Arknights from the Play Store inside the emulator and log in once.")
            size = _adb(st.adb_path, st.adb_address, "shell", "wm", "size")
            m = re.findall(r"(\d+)x(\d+)", size)
            if m:
                w, h = map(int, m[-1])             # override size if set, else physical
                w, h = max(w, h), min(w, h)
                good = (w, h) == (1920, 1080)
                add("resolution", "Resolution 1920×1080", good,
                    f"Now {w}×{h}. MAA only supports 1920×1080 on the Global server." if not good else "",
                    fix="resolution" if (not good and isinstance(emu, MuMu)) else None)

    # Optional bits
    add("pin", "Phone PIN set", True if auth.pin_is_set() else None,
        "" if auth.pin_is_set() else "Optional. Set one under 'Phone access' to use the panel from your phone.")
    inv = inventory.info()
    add("depot", "Depot scanned (for the Planner)", True if inv.get("depot_updated") else None,
        "" if inv.get("depot_updated") else "Optional. Planner tab → Scan with MAA.")

    problems = [c for c in checks if c["ok"] is False]
    return {"ok": not problems, "checks": checks}


def fix_resolution() -> str:
    """MuMu only: switch instance to its built-in 1920x1080 preset. Needs a restart."""
    emu = get_emulator()
    if not isinstance(emu, MuMu):
        raise EmulatorError("Automatic fix is only available for MuMu. Change it in your emulator's settings.")
    emu._run("setting", "-v", emu.index, "-k", "resolution_mode", "-val", "tablet.1")
    emu.shutdown(log=lambda s: None)
    return "Set to 1920×1080. The emulator was closed so it takes effect - the next job starts it again."
