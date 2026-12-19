"""[ADD-ON] New versions of MAA itself (MaaCore): check, ask, and only then update.

`maa hot-update` (before every job) only refreshes part of MAA's data. A game update can need a
newer MaaCore: on 2026-12-17 the game changed its multi-run list and MAA needed 6.23.5 for it.

- Every 12 hours the panel looks up the newest stable version. If it's newer, the app asks.
- Nothing is installed without a yes. "Not now" asks again after 12 hours.
- The update runs as a job of its own in the queue, so it never replaces MAA while MAA is working.
- Stopped or crashed halfway: a marker in data/maa-update.json stays, and the next job finishes
  the update you said yes to, so a half-replaced MAA never runs.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import Callable

from .events import _ver

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "data" / "maa-update.json"
URL = "https://api.maa.plus/MaaAssistantArknights/api/version/stable.json"   # what maa-cli uses too
EVERY = 12 * 3600         # between checks, and between asking again after "Not now"
RETRY = 10 * 60           # no internet: look again soon
LIMIT = 20 * 60           # give up on a hanging download
KIND = "maaupdate"        # the job's kind
UPDATE = ["maa", "update", "--batch"]
REINSTALL = ["maa", "install", "--force", "--batch"]

_lock = threading.Lock()
_installed: str | None = None      # version() starts maa.exe, so remember it


def _load() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(**changes) -> None:
    with _lock:
        try:
            FILE.parent.mkdir(parents=True, exist_ok=True)
            FILE.write_text(json.dumps({**_load(), **changes}), encoding="utf-8")
        except OSError:
            pass


def version() -> str | None:
    """Installed MaaCore version, e.g. "6.23.5". None = missing or broken."""
    try:
        out = subprocess.run(["maa", "version"], capture_output=True, text=True, timeout=30,
                             creationflags=subprocess.CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"MaaCore\s+v?(\d[\w.\-]*)", out or "")
    return m.group(1) if m else None


def _latest_online() -> str:
    req = urllib.request.Request(URL, headers={"User-Agent": "ak-auto-daily"})
    with urllib.request.urlopen(req, timeout=15) as r:
        v = str(json.loads(r.read())["version"]).lstrip("v")
    if _ver(v) == (0, 0, 0, 0):
        raise ValueError(f"unexpected version {v!r}")
    return v


# ---------------------------------------------------------------- check + ask
def _waiting(d: dict, key: str, now: float) -> bool:
    return now < (d.get(key) or 0) <= now + EVERY        # (clock set back: don't wait for years)


def check(force: bool = False, now: float | None = None) -> bool:
    """Look up the newest version if it's time (or force). True = it looked and got an answer."""
    now = now or time.time()
    if not force and _waiting(_load(), "next_check", now):
        return False
    try:
        latest = _latest_online()
    except Exception:
        _save(next_check=now + RETRY)
        return False
    _save(latest=latest, next_check=now + EVERY)
    return True


def info(now: float | None = None) -> dict:
    """For the app: versions, and whether to ask now."""
    global _installed
    if _installed is None:
        _installed = version()
    d, now = _load(), now or time.time()
    latest = d.get("latest")
    avail = bool(_installed and latest and _ver(latest) > _ver(_installed))
    return {"current": _installed, "latest": latest, "available": avail,
            "ask": avail and not _waiting(d, "ask_after", now)}


def not_now() -> None:
    _save(ask_after=time.time() + EVERY)


def start_loop(emit: Callable[[dict], None], say: Callable[..., None]) -> None:
    """Every minute: check if it's due, and tell the open app when there's something to ask."""
    def loop():
        asked = None
        while True:
            try:
                check()
                i = info()
                if i["ask"] != asked:
                    if i["ask"]:
                        say(f"MAA {i['latest']} is available (you have {i['current']}). "
                            "The app asks before installing it.")
                    if asked is not None or i["ask"]:
                        emit({"type": "maa_update"})
                    asked = i["ask"]
            except Exception as e:      # keep the loop alive
                say(f"MAA update check: {e}", "WARN")
            time.sleep(60)
    threading.Thread(target=loop, daemon=True, name="maa-update-check").start()


# ---------------------------------------------------------------- install
def needs_repair() -> bool:
    """An update you said yes to didn't finish."""
    return bool(_load().get("installing"))


def _cache() -> Path:
    return Path(os.environ.get("MAA_CACHE_DIR") or ROOT / "tools" / "maa-cache")


def _clean_downloads(keep: str) -> None:
    """Old MAA downloads are ~280 MB each: keep only the installed version's."""
    for z in _cache().glob("MAA-v*.zip"):
        if f"-v{keep}-" not in z.name:
            try:
                z.unlink()
            except OSError:
                pass


def _download_started(since: float) -> bool:
    try:
        return any(z.stat().st_mtime >= since - 2 for z in _cache().glob("MAA-v*"))
    except OSError:
        return True


def install(execute: Callable[[list[str]], int], say: Callable[..., None],
            stopped: Callable[[], bool] = lambda: False) -> bool:
    """Install the newest stable MAA. execute(cmd) -> exit code. True = it worked.
    Raises RuntimeError if MAA doesn't work at all afterwards."""
    global _installed
    repair, start, before = needs_repair(), time.time(), version()
    if repair:
        say("The last MAA update didn't finish. Installing MAA again...", "WARN")
    _save(installing=True)
    code = execute(REINSTALL if repair or before is None else UPDATE)
    if stopped():
        return False                      # the marker stays: the next job finishes it
    after = _installed = version()
    if after is None:
        raise RuntimeError("MAA isn't working after the update. Check your internet connection and "
                           "start the job again, or run Install.bat.")
    if code != 0:
        # download never started = nothing was touched; otherwise reinstall next time
        _save(installing=repair or _download_started(start))
        say(f"Couldn't update MAA - going on with version {after}.", "WARN")
        return False
    _save(installing=False)
    _clean_downloads(after)
    say(f"MAA updated: {before or 'unknown'} -> {after}." if after != before
        else f"MAA is on the newest version ({after}).")
    return True
