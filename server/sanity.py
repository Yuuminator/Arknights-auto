"""[ADD-ON] Your sanity, as last read by MAA, plus an estimate for now.

MAA prints "Current sanity: 5/210" whenever it farms. We keep the last reading and add
1 sanity every 6 minutes (the game's regen rate) up to the maximum.
"""
from __future__ import annotations

import json
import time
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "sanity.json"
REGEN_SECS = 360          # 1 sanity / 6 min
ANNIHILATION_COST = 25


def record(cur: int, mx: int, now: float | None = None) -> None:
    try:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps({"cur": int(cur), "max": int(mx), "t": now or time.time()}), encoding="utf-8")
    except OSError:
        pass


def estimate(now: float | None = None) -> dict:
    now = now or time.time()
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"known": False}
    cur, mx, t = int(d["cur"]), int(d["max"]), float(d["t"])
    gained = max(0, int((now - t) // REGEN_SECS))
    est = cur if cur >= mx else min(mx, cur + gained)
    full_at = None if est >= mx else t + (mx - cur) * REGEN_SECS
    return {"known": True, "now": est, "max": mx, "read": cur, "read_at": t, "full_at": full_at,
            "regen_secs": REGEN_SECS}


@lru_cache(maxsize=256)
def _cost(code: str, bucket: int) -> int | None:
    from addons.planner.data import load
    on_global, elsewhere = None, None
    for s in load("stages"):
        if (s.get("code") or "").upper() != code or not s.get("apCost"):
            continue
        if "tough" in s.get("stageId", "") or "#" in s.get("stageId", ""):
            continue
        if (s.get("existence") or {}).get("US", {}).get("exist"):
            on_global = on_global or int(s["apCost"])
        else:
            elsewhere = elsewhere or int(s["apCost"])   # e.g. an event rerun Penguin hasn't marked yet
    return on_global or elsewhere


def stage_cost(code: str) -> int | None:
    """Sanity per run for a stage code (1-7 -> 6), or None if unknown."""
    code = (code or "").strip().upper()
    if not code:
        return None
    if code == "ANNIHILATION":
        return ANNIHILATION_COST
    try:
        return _cost(code, int(time.time() // 86400))
    except Exception:
        return None
