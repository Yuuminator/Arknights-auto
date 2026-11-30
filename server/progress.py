"""[ADD-ON] What the app has done today / this week: dailies and Annihilation runs.

Only counts what ran through this app (MAA can't read the in-game mission or Orundum
counters). Resets follow the Global server: every day at 04:00 UTC-7, and the week on
Monday 04:00 UTC-7.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "progress.json"

RESET_UTC_SECS = 11 * 3600   # 04:00 UTC-7 = 11:00 UTC
DAY = 86400
WEEK = 7 * DAY
ANNI_ORUNDUM_CAP = 1800      # Orundum you can get from Annihilation per week
ANNI_ORUNDUM_PER_RUN = 400   # a full 400-kill clear (what auto-deploy repeats)
ANNI_WEEK_RUNS = -(-ANNI_ORUNDUM_CAP // ANNI_ORUNDUM_PER_RUN)   # 5 (the 5th gives the last 200)


def day_start(now: float) -> float:
    """Start of the current game day (last 04:00 UTC-7)."""
    return ((now - RESET_UTC_SECS) // DAY) * DAY + RESET_UTC_SECS


def week_start(now: float) -> float:
    """Start of the current game week (last Monday 04:00 UTC-7)."""
    d = day_start(now)
    weekday = time.gmtime(d - RESET_UTC_SECS).tm_wday     # 0 = Monday (in UTC-7 terms)
    return d - weekday * DAY


def _load() -> dict:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(d), encoding="utf-8")
    except OSError:
        pass


def record_daily(now: float | None = None) -> None:
    """The Daily routine finished."""
    d = _load()
    d["daily_at"] = now or time.time()
    _save(d)


def record_rewards(now: float | None = None) -> None:
    """MAA claimed the daily/weekly mission rewards (Award task completed)."""
    d = _load()
    d["rewards_at"] = now or time.time()
    _save(d)


def record_annihilation(runs: int = 1, now: float | None = None) -> None:
    now = now or time.time()
    d = _load()
    keep = [t for t in d.get("anni", []) if t >= week_start(now) - WEEK]   # drop old weeks
    d["anni"] = keep + [now] * max(0, int(runs))
    _save(d)


def summary(now: float | None = None) -> dict:
    now = now or time.time()
    d = _load()
    today, week = day_start(now), week_start(now)
    daily_at = d.get("daily_at") if (d.get("daily_at") or 0) >= today else None
    rewards_at = d.get("rewards_at") if (d.get("rewards_at") or 0) >= today else None
    runs = sum(1 for t in d.get("anni", []) if t >= week)
    return {
        "daily": {"done": bool(daily_at or rewards_at), "daily_at": daily_at, "rewards_at": rewards_at,
                  "resets_at": today + DAY},
        "annihilation": {"runs": runs, "max": ANNI_WEEK_RUNS, "left": max(0, ANNI_WEEK_RUNS - runs),
                         "orundum": min(ANNI_ORUNDUM_CAP, runs * ANNI_ORUNDUM_PER_RUN),
                         "orundum_cap": ANNI_ORUNDUM_CAP, "resets_at": week + WEEK},
    }
