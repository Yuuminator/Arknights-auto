"""[ADD-ON] MuMu Player 12 launcher.

MAA (maa-cli) can open Arknights inside a running emulator, but it cannot start
the emulator. This module does that with MuMu's own MuMuManager.exe, waits until
Android has booted and ADB answers, and reports the ADB address for MAA.

CLI (prints JSON):
    python -m addons.emulator.mumu status
    python -m addons.emulator.mumu ensure      # start if needed, wait until ready
    python -m addons.emulator.mumu shutdown
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import pathlib
import tomllib
import winreg
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILE = ROOT / "config" / "emulator.toml"
CONFIG_EXAMPLE = ROOT / "config" / "emulator.example.toml"

DEFAULT_DIRS = [
    r"C:\Program Files\Netease\MuMuPlayerGlobal-12.0",
    r"C:\Program Files\Netease\MuMuPlayer-12.0",
    r"D:\Program Files\Netease\MuMuPlayerGlobal-12.0",
    r"D:\Program Files\Netease\MuMuPlayer-12.0",
]
MANAGER_SUBPATHS = [r"nx_main\MuMuManager.exe", r"shell\MuMuManager.exe"]

# MuMu's own windows and its virtual machine. Force-closed when MuMu hangs. MuMuVMMSVC
# (its background service) is left alone; it recovers by itself.
MUMU_PROCESSES = ["MuMuNxMain.exe", "MuMuNxDevice.exe", "MuMuPlayer.exe",
                  "MuMuVMMHeadless.exe", "MuMuManager.exe"]


class EmulatorError(RuntimeError):
    pass


@dataclass
class Status:
    process_started: bool
    android_started: bool
    adb_address: str | None
    adb_path: str | None
    raw: dict
    maa_config: str = "MuMuEmulator12"     # MAA connection preset for this emulator
    emulator: str = "MuMu Player 12"

    def as_dict(self) -> dict:
        return {
            "emulator": self.emulator,
            "process_started": self.process_started,
            "android_started": self.android_started,
            "adb_address": self.adb_address,
            "adb_path": self.adb_path,
        }


def load_config() -> dict:
    path = CONFIG_FILE if CONFIG_FILE.exists() else CONFIG_EXAMPLE
    # utf-8-sig: accept files saved with a BOM (e.g. by Notepad / PowerShell 5)
    return tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8-sig"))


def _registry_install_dirs(match: str = "MuMu") -> list[str]:
    dirs: list[str] = []
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, key in roots:
        try:
            with winreg.OpenKey(hive, key) as k:
                for i in range(winreg.QueryInfoKey(k)[0]):
                    try:
                        with winreg.OpenKey(k, winreg.EnumKey(k, i)) as sub:
                            name = winreg.QueryValueEx(sub, "DisplayName")[0]
                            if match.lower() not in str(name).lower():
                                continue
                            uninstall = str(winreg.QueryValueEx(sub, "UninstallString")[0]).strip('"')
                            dirs.append(str(Path(uninstall).parent))
                    except OSError:
                        continue
        except OSError:
            continue
    return dirs


def find_manager(cfg: dict | None = None) -> Path:
    cfg = cfg if cfg is not None else load_config()
    configured = (cfg.get("mumu_manager") or "").strip()
    if configured:
        p = Path(configured)
        if p.is_file():
            return p
        raise EmulatorError(f"mumu_manager in config/emulator.toml not found: {p}")
    for d in _registry_install_dirs() + DEFAULT_DIRS:
        for sub in MANAGER_SUBPATHS:
            p = Path(d) / sub
            if p.is_file():
                return p
    raise EmulatorError(
        "MuMuManager.exe not found. Set mumu_manager in config/emulator.toml "
        r"(e.g. C:\Program Files\Netease\MuMuPlayerGlobal-12.0\nx_main\MuMuManager.exe)."
    )


class MuMu:
    name = "MuMu Player 12"

    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg if cfg is not None else load_config()
        self.manager = find_manager(self.cfg)
        self.index = str(self.cfg.get("vm_index", 0))

    # MuMuManager returns non-zero exit codes even on success, so we read its JSON instead.
    def _run(self, *args: str, timeout: float = 60) -> dict:
        try:
            proc = subprocess.run(
                [str(self.manager), *args],
                capture_output=True,
                timeout=timeout,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except subprocess.TimeoutExpired:
            raise EmulatorError(f"MuMu isn't responding (MuMuManager '{args[0]}' got no answer "
                                f"in {int(timeout)} s).") from None
        out = proc.stdout.decode("utf-8", errors="replace").strip()
        start = out.find("{")
        if start == -1:
            return {"_text": out, "_code": proc.returncode}
        try:
            return json.loads(out[start:])
        except json.JSONDecodeError:
            return {"_text": out, "_code": proc.returncode}

    def adb_path(self) -> str | None:
        for p in (self.manager.parent / "adb.exe", self.manager.parent.parent / "shell" / "adb.exe"):
            if p.is_file():
                return str(p)
        return None

    def status(self) -> Status:
        info = self._run("info", "-v", self.index, timeout=30)
        process = bool(info.get("is_process_started"))
        android = bool(info.get("is_android_started"))
        address = None
        ip, port = info.get("adb_host_ip"), info.get("adb_port")
        if android and ip and port:
            address = f"{ip}:{port}"
        elif android:
            adb = self._run("adb", "-v", self.index, timeout=30)
            ip, port = adb.get("adb_host") or adb.get("adb_host_ip"), adb.get("adb_port")
            if ip and port:
                address = f"{ip}:{port}"
        return Status(process, android, address, self.adb_path(), info)

    def _adb_ok(self, address: str) -> bool:
        adb = self.adb_path()
        if not adb:
            return True  # can't check; trust MuMu's own report
        try:
            subprocess.run([adb, "connect", address], capture_output=True, timeout=15,
                           creationflags=subprocess.CREATE_NO_WINDOW)
            r = subprocess.run([adb, "-s", address, "shell", "getprop", "sys.boot_completed"],
                               capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            return r.stdout.decode(errors="replace").strip() == "1"
        except (subprocess.TimeoutExpired, OSError):
            return False

    def _ready(self) -> Status | None:
        """The status if Android is up and ADB answers, else None. A hung MuMuManager counts
        as "not ready yet", not as a crash."""
        try:
            st = self.status()
        except EmulatorError:
            return None
        if st.android_started and st.adb_address and self._adb_ok(st.adb_address):
            return st
        return None

    def ensure_running(self, log=print) -> Status:
        """Start MuMu if needed and wait until it's ready. If it hangs or doesn't boot in
        time, force-close it and start it fresh (boot_retries more times, default 2)."""
        st = self._ready()
        if st:
            log(f"[emulator] MuMu already running, ADB {st.adb_address}")
            return st
        tries = 1 + max(0, int(self.cfg.get("boot_retries", 2)))
        for n in range(1, tries + 1):
            if n > 1:
                log(f"[emulator] MuMu is stuck. Force-closing it and starting it again "
                    f"(try {n} of {tries})...")
                self.force_kill(log)
                time.sleep(5)
            try:
                if n > 1 or not self.status().process_started:
                    log("[emulator] starting MuMu Player...")
                    self._run("control", "-v", self.index, "launch", timeout=120)
            except EmulatorError as e:
                log(f"[emulator] {e}")
                continue
            deadline = time.monotonic() + float(self.cfg.get("boot_timeout", 180))
            while time.monotonic() < deadline:
                time.sleep(3)
                st = self._ready()
                if st:
                    log(f"[emulator] ready, ADB {st.adb_address}")
                    return st
        raise EmulatorError(f"MuMu didn't start after {tries} tries, even after force-closing it. "
                            "Try restarting the PC.")

    def force_kill(self, log=print) -> None:
        """Kill every MuMu window/VM process (for when MuMu itself is frozen)."""
        for image in MUMU_PROCESSES:
            try:
                subprocess.run(["taskkill", "/F", "/T", "/IM", image], capture_output=True,
                               timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
            except (OSError, subprocess.TimeoutExpired):
                pass
        log("[emulator] force-closed MuMu")

    def shutdown(self, log=print) -> None:
        log("[emulator] shutting down MuMu Player")
        try:
            self._run("control", "-v", self.index, "shutdown", timeout=30)
        except EmulatorError:
            self.force_kill(log)        # MuMu is frozen: close it the hard way


PROFILE_FILE = ROOT / "config" / "maa" / "profiles" / "default.toml"

PROFILE_TEMPLATE = """\
# GENERATED by addons/emulator/mumu.py on every run (ADD-ON). Do not edit; this file is not committed.
# To change MAA options, edit config/maa/profiles/default.example.toml instead.
{example}
[connection]
adb_path = '{adb_path}'
address = "{address}"
config = "{maa_config}"
"""


def write_maa_profile(st: Status) -> Path:
    """Write MAA's connection profile with the ADB path/port MuMu is actually using."""
    example = (PROFILE_FILE.parent / "default.example.toml").read_text(encoding="utf-8")
    example = "\n".join(l for l in example.splitlines() if not l.startswith("#!"))
    PROFILE_FILE.write_text(
        PROFILE_TEMPLATE.format(example=example, adb_path=st.adb_path or "adb", address=st.adb_address,
                                maa_config=st.maa_config),
        encoding="utf-8",
    )
    return PROFILE_FILE


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    try:
        from .emulators import get_emulator
        m = get_emulator()
        if cmd == "status":
            print(json.dumps(m.status().as_dict()))
        elif cmd == "ensure":
            st = m.ensure_running(log=lambda s: print(s, file=sys.stderr))
            write_maa_profile(st)
            print(json.dumps(st.as_dict()))
        elif cmd == "shutdown":
            m.shutdown(log=lambda s: print(s, file=sys.stderr))
            print(json.dumps({"ok": True}))
        elif cmd == "raw":
            print(json.dumps(m.status().raw, indent=2))
        else:
            print(f"unknown command: {cmd}", file=sys.stderr)
            return 2
    except EmulatorError as e:
        print(json.dumps({"error": str(e)}))
        return 1
    return 0


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.exit(main(sys.argv))
