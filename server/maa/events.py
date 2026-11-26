"""Open event stages that MAA can navigate to on the Global (YoStarEN) client.

Source: MAA's own stage-activity feed (the same file MAA GUI uses). It is not part of
the resources maa-cli downloads, so we fetch it and cache it in data/.
"""
from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data" / "StageActivityV2.json"
URL = "https://api.maa.plus/MaaAssistantArknights/api/gui/StageActivityV2.json"
CLIENT = "YoStarEN"
MAX_AGE = 6 * 3600

_core_version: tuple[int, ...] | None = None


def _ver(s: str) -> tuple[int, ...]:
    m = re.match(r"v?(\d+)\.(\d+)\.(\d+)(-[a-z]+\.?\d*)?", s.strip())
    if not m:
        return (0, 0, 0, 0)
    pre = 0 if m.group(4) else 1  # 6.22.1-beta.1 < 6.22.1
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), pre)


def core_version() -> tuple[int, ...]:
    global _core_version
    if _core_version is None:
        try:
            out = subprocess.run(["maa", "version"], capture_output=True, text=True, timeout=20,
                                 creationflags=subprocess.CREATE_NO_WINDOW).stdout
            m = re.search(r"MaaCore\s+(v[\w.\-]+)", out)
            _core_version = _ver(m.group(1)) if m else (0, 0, 0, 0)
        except (OSError, subprocess.TimeoutExpired):
            _core_version = (0, 0, 0, 0)
    return _core_version


def _load(force: bool = False) -> dict:
    fresh = CACHE.exists() and time.time() - CACHE.stat().st_mtime < MAX_AGE
    if force or not fresh:
        try:
            req = urllib.request.Request(URL, headers={"User-Agent": "ak-auto-daily"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = r.read()
            json.loads(data)  # validate before replacing the cache
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_bytes(data)
        except Exception:
            if not CACHE.exists():
                return {}
    return json.loads(CACHE.read_text(encoding="utf-8"))


def _parse_time(s: str) -> datetime:
    return datetime.strptime(s, "%Y/%m/%d %H:%M:%S").replace(tzinfo=timezone.utc)


def open_events(now: datetime | None = None, force: bool = False) -> list[dict]:
    """[{event, ends, stages: [{code, note}]}] for events open now and supported by our MaaCore."""
    now = now or datetime.now(timezone.utc)
    data = _load(force).get(CLIENT, {}).get("sideStoryStage", {}) or {}
    core = core_version()
    events = []
    for key, ev in data.items():
        act = ev.get("Activity", {})
        try:
            start, end = _parse_time(act["UtcStartTime"]), _parse_time(act["UtcExpireTime"])
        except (KeyError, ValueError):
            continue
        if not (start <= now <= end):
            continue
        if _ver(ev.get("MinimumRequired", "v0.0.0")) > core:
            continue
        stages = [{"code": s["Value"], "label": s.get("Display", s["Value"]), "note": s.get("Drop", "")}
                  for s in ev.get("Stages", []) if s.get("Value")]
        if stages:
            events.append({"event": act.get("Tip") or key, "key": key,
                           "ends": end.isoformat(), "stages": stages})
    return events


def all_event_codes() -> set[str]:
    return {s["code"].upper() for e in open_events() for s in e["stages"]}


if __name__ == "__main__":
    print(json.dumps(open_events(), indent=2))
