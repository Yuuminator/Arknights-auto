"""[ADD-ON] Picks and drives the emulator. MAA can't start an emulator; this can.

Supported (config/emulator.toml -> type):
  "mumu"        MuMu Player 12 (Global or CN)        - start/stop via MuMuManager.exe
  "ldplayer"    LDPlayer 9                           - start/stop via ldconsole.exe
  "bluestacks"  BlueStacks 5                         - start via HD-Player.exe
  "manual"      any emulator/phone you start yourself - just connects to `address` over ADB
  "auto"        first one found in the order above (default)

Every emulator object has: name, status(), ensure_running(log), shutdown(log).
Only MuMu has been tested on a real machine so far; LDPlayer/BlueStacks follow
their documented command-line tools.
"""
from __future__ import annotations

import re
import subprocess
import time
import winreg
from pathlib import Path

from .mumu import EmulatorError, MuMu, Status, _registry_install_dirs, load_config

NO_WINDOW = subprocess.CREATE_NO_WINDOW


def _run(cmd: list[str], timeout: float = 30) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        return (r.stdout or b"").decode("utf-8", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return ""


def adb_ready(adb: str | None, address: str) -> bool:
    if not adb:
        return False
    _run([adb, "connect", address], 15)
    return _run([adb, "-s", address, "shell", "getprop", "sys.boot_completed"], 15).strip() == "1"


def _process_running(image: str) -> bool:
    out = _run(["tasklist", "/FI", f"IMAGENAME eq {image}", "/NH"])
    return image.lower() in out.lower()


class _Base:
    name = "Emulator"
    maa_config = "General"

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.index = int(cfg.get("vm_index", 0))

    def _status(self, process: bool, address: str | None, adb: str | None) -> Status:
        android = bool(process and address and adb_ready(adb, address))
        return Status(process, android, address, adb, {}, self.maa_config, self.name)

    def _wait(self, log) -> Status:
        deadline = time.monotonic() + float(self.cfg.get("boot_timeout", 180))
        while time.monotonic() < deadline:
            time.sleep(3)
            st = self.status()
            if st.android_started:
                log(f"[emulator] {self.name} ready, ADB {st.adb_address}")
                return st
        raise EmulatorError(f"{self.name} did not finish booting in time "
                            "(boot_timeout in config/emulator.toml).")

    def shutdown(self, log=print) -> None:
        log(f"[emulator] {self.name}: shut it down yourself (not supported).")


# ---------------------------------------------------------------------- LDPlayer 9
class LDPlayer(_Base):
    name = "LDPlayer 9"
    maa_config = "LDPlayer"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.dir = self.find(cfg)
        if not self.dir:
            raise EmulatorError("LDPlayer not found. Set ldplayer_dir in config/emulator.toml.")
        self.console = str(self.dir / "ldconsole.exe")
        self.adb = str(self.dir / "adb.exe")

    @staticmethod
    def find(cfg: dict | None = None) -> Path | None:
        cands = [(cfg or {}).get("ldplayer_dir") or ""]
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for key in (r"Software\leidian\ldplayer9", r"Software\XuanZhi\LDPlayer9"):
                try:
                    with winreg.OpenKey(hive, key) as k:
                        cands.append(winreg.QueryValueEx(k, "InstallDir")[0])
                except OSError:
                    pass
        cands += _registry_install_dirs("LDPlayer")
        cands += [r"C:\LDPlayer\LDPlayer9", r"D:\LDPlayer\LDPlayer9", r"C:\leidian\LDPlayer9"]
        for c in cands:
            if c and (Path(c) / "ldconsole.exe").is_file():
                return Path(c)
        return None

    def address(self) -> str:
        return f"127.0.0.1:{5555 + 2 * self.index}"

    def status(self) -> Status:
        running = "running" in _run([self.console, "isrunning", "--index", str(self.index)]).lower()
        return self._status(running, self.address(), self.adb)

    def ensure_running(self, log=print) -> Status:
        st = self.status()
        if st.android_started:
            log(f"[emulator] {self.name} already running, ADB {st.adb_address}")
            return st
        if not st.process_started:
            log(f"[emulator] starting {self.name}...")
            _run([self.console, "launch", "--index", str(self.index)], 60)
        return self._wait(log)

    def shutdown(self, log=print) -> None:
        log(f"[emulator] shutting down {self.name}")
        _run([self.console, "quit", "--index", str(self.index)], 60)


# ---------------------------------------------------------------------- BlueStacks 5
class BlueStacks(_Base):
    name = "BlueStacks 5"
    maa_config = "BlueStacks"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        found = self.find(cfg)
        if not found:
            raise EmulatorError("BlueStacks 5 not found. Set bluestacks_dir in config/emulator.toml.")
        self.dir, self.data_dir = found
        self.instance = cfg.get("bluestacks_instance") or self._default_instance()
        self.adb = str(self.dir / "HD-Adb.exe")

    @staticmethod
    def find(cfg: dict | None = None) -> tuple[Path, Path] | None:
        install, data = (cfg or {}).get("bluestacks_dir") or "", ""
        for key in (r"SOFTWARE\BlueStacks_nxt", r"SOFTWARE\BlueStacks_bgp64"):
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
                    install = install or winreg.QueryValueEx(k, "InstallDir")[0]
                    data = winreg.QueryValueEx(k, "UserDefinedDir")[0]
                    break
            except OSError:
                continue
        install = install or r"C:\Program Files\BlueStacks_nxt"
        data = data or r"C:\ProgramData\BlueStacks_nxt"
        if (Path(install) / "HD-Player.exe").is_file():
            return Path(install), Path(data)
        return None

    def _conf(self) -> str:
        try:
            return (self.data_dir / "bluestacks.conf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def _default_instance(self) -> str:
        names = re.findall(r'bst\.instance\.([A-Za-z0-9_]+)\.status\.adb_port', self._conf())
        return names[0] if names else "Pie64"

    def address(self) -> str | None:
        m = re.search(rf'bst\.instance\.{re.escape(self.instance)}\.status\.adb_port="(\d+)"', self._conf())
        return f"127.0.0.1:{m.group(1)}" if m else "127.0.0.1:5555"

    def status(self) -> Status:
        return self._status(_process_running("HD-Player.exe"), self.address(), self.adb)

    def ensure_running(self, log=print) -> Status:
        st = self.status()
        if st.android_started:
            log(f"[emulator] {self.name} already running, ADB {st.adb_address}")
            return st
        if not st.process_started:
            log(f"[emulator] starting {self.name} ({self.instance})...")
            subprocess.Popen([str(self.dir / "HD-Player.exe"), "--instance", self.instance],
                             creationflags=NO_WINDOW)
        return self._wait(log)


# ---------------------------------------------------------------------- manual
class Manual(_Base):
    """You start the emulator yourself; we only connect to it."""
    name = "Emulator (manual)"
    maa_config = "General"

    def __init__(self, cfg: dict):
        super().__init__(cfg)
        self.addr = cfg.get("address") or "127.0.0.1:5555"
        self.adb = cfg.get("adb_path") or self._any_adb()

    @staticmethod
    def _any_adb() -> str | None:
        for d in _registry_install_dirs("MuMu") + _registry_install_dirs("LDPlayer"):
            for sub in ("nx_main\\adb.exe", "shell\\adb.exe", "adb.exe"):
                if (Path(d) / sub).is_file():
                    return str(Path(d) / sub)
        found = _run(["where", "adb"]).splitlines()
        return found[0].strip() if found else None

    def status(self) -> Status:
        ok = adb_ready(self.adb, self.addr)
        return Status(ok, ok, self.addr, self.adb, {}, self.maa_config, self.name)

    def ensure_running(self, log=print) -> Status:
        st = self.status()
        if st.android_started:
            log(f"[emulator] connected to {self.addr}")
            return st
        if not self.adb:
            raise EmulatorError("No adb.exe found. Set adb_path in config/emulator.toml.")
        raise EmulatorError(f"Nothing answers on {self.addr}. Start your emulator first, "
                            "or fix `address` in config/emulator.toml.")


# ---------------------------------------------------------------------- choose
KINDS = {"mumu": MuMu, "ldplayer": LDPlayer, "bluestacks": BlueStacks, "manual": Manual}


def detect() -> str | None:
    """Which supported emulator is installed on this PC (first match)."""
    from .mumu import find_manager
    try:
        find_manager({})
        return "mumu"
    except EmulatorError:
        pass
    if LDPlayer.find({}):
        return "ldplayer"
    if BlueStacks.find({}):
        return "bluestacks"
    return None


def get_emulator(cfg: dict | None = None):
    cfg = cfg if cfg is not None else load_config()
    kind = (cfg.get("type") or "auto").lower()
    if kind == "auto":
        kind = detect() or "manual"
    if kind not in KINDS:
        raise EmulatorError(f"Unknown emulator type '{kind}' in config/emulator.toml.")
    return KINDS[kind](cfg)
