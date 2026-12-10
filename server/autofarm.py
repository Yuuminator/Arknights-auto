"""[ADD-ON] Auto-farm: once a day at a time you pick, farm a stage until sanity runs out, then
(optionally) the credit store and the daily/weekly rewards. Stored in data/autofarm.json.

- Runs at most once per calendar day (PC local time).
- If the PC was off or asleep at that time, it runs as soon as the app is up later that day.
- Turning it on (or changing the time) after today's time has passed starts tomorrow, so
  saving the setting never kicks off a surprise run.
- "Sleep until then" (its own switch): Windows wakes the PC for it, and afterwards the PC goes
  back to sleep if the app woke it and nobody is using it (same rules as the base shifts).
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "autofarm.json"
DEFAULTS = {
    "enabled": False,
    "time": "18:00",          # HH:MM, PC local time
    "stage": "",
    "mall": True,             # credit store & friends after farming
    "award": True,            # daily + weekly rewards at the end
    "recruit": True,          # recruitments first (the daily mission wants 3)
    "recruit_times": 3,
    "recruit_expedite": False,  # use Expedited Plans when the slots are still busy
    "anni": False,            # Annihilation first, until this week's Orundum is all collected
    "potions_on": False,      # use Sanity Potions every run (never Originite Prime)
    "potions": 3,             # ...exactly this many: it farms the sanity you have, then uses them one by one
    "sleep": False,           # Windows wakes the PC for it; afterwards it sleeps again if unused
    "sleep_idle_minutes": 10, # ...and nobody touched it for this long
    "last_run": "",           # YYYY-MM-DD of the last day it ran (or was skipped on purpose)
}


def _parse_time(t: str) -> tuple[int, int]:
    h, m = str(t).strip().split(":")
    h, m = int(h), int(m)
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("time must be HH:MM")
    return h, m


def get() -> dict:
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {k: saved.get(k, v) for k, v in DEFAULTS.items()}


def _write(s: dict) -> dict:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(s), encoding="utf-8")
    return s


def today_at(s: dict, now: datetime) -> datetime:
    h, m = _parse_time(s["time"])
    return now.replace(hour=h, minute=m, second=0, microsecond=0)


def update(changes: dict, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    s = get()
    before = (s["enabled"], s["time"])
    for k in ("enabled", "mall", "award", "sleep", "recruit", "recruit_expedite", "potions_on", "anni"):
        if changes.get(k) is not None:
            s[k] = bool(changes[k])
    if changes.get("time") is not None:
        h, m = _parse_time(changes["time"])
        s["time"] = f"{h:02d}:{m:02d}"
    if changes.get("potions") is not None:
        s["potions"] = max(1, min(99, int(changes["potions"])))
    if changes.get("recruit_times") is not None:
        s["recruit_times"] = max(1, min(10, int(changes["recruit_times"])))
    if changes.get("sleep_idle_minutes") is not None:
        s["sleep_idle_minutes"] = max(1, min(120, int(changes["sleep_idle_minutes"])))
    if changes.get("stage") is not None:
        s["stage"] = str(changes["stage"]).strip().upper()
    if s["enabled"] and not s["stage"]:
        raise ValueError("Pick a stage first.")
    # just turned on / moved the time, and today's time already passed -> start tomorrow
    if s["enabled"] and (s["enabled"], s["time"]) != before and now >= today_at(s, now):
        s["last_run"] = now.strftime("%Y-%m-%d")
    return _write(s)


def is_due(s: dict, now: datetime) -> bool:
    return bool(s["enabled"] and s["stage"] and now >= today_at(s, now)
                and s["last_run"] != now.strftime("%Y-%m-%d"))


def next_run(s: dict, now: datetime | None = None) -> float | None:
    """Epoch seconds of the next scheduled run (None = off)."""
    if not (s["enabled"] and s["stage"]):
        return None
    now = now or datetime.now()
    t = today_at(s, now)
    if s["last_run"] == now.strftime("%Y-%m-%d"):
        t += timedelta(days=1)
    elif now >= t:
        return time.time()            # due now
    return t.timestamp()


def mark_ran(now: datetime | None = None) -> dict:
    s = get()
    s["last_run"] = (now or datetime.now()).strftime("%Y-%m-%d")
    return _write(s)


def wake_at(s: dict | None = None) -> float | None:
    """When Windows should wake the PC for auto-farm (None = it doesn't want a wake-up)."""
    s = s or get()
    return next_run(s) if s["sleep"] else None


def public(s: dict | None = None) -> dict:
    s = s or get()
    out = {**s, "next_run": next_run(s)}
    if s["enabled"] and s["sleep"]:
        from addons.base.sleeper import wake_timers_allowed
        out["wake_timers"] = wake_timers_allowed()
    return out


def start_loop(queue: Callable[[dict], None], say: Callable[..., None]) -> None:
    """Every minute: if today's run is due, mark the day and queue the job."""
    def loop():
        while True:
            time.sleep(60)
            try:
                s = get()
                if is_due(s, datetime.now()):
                    mark_ran()
                    queue(s)
            except Exception as e:      # keep the loop alive
                say(f"Auto-farm: {e}", "WARN")
    threading.Thread(target=loop, daemon=True, name="auto-farm").start()
