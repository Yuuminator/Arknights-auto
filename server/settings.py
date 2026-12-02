"""[ADD-ON] Panel settings that change how MAA farms. Stored in data/settings.json.

Originite Prime is deliberately NOT a setting: every farm job is built with stone = 0.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "data" / "settings.json"
DEFAULTS = {
    "use_potions": False,   # Sanity Potions when sanity runs out
    "potion_max": 1,        # most potions one farming job may use
    "close_emulator_after_auto": True,   # close MuMu when automatic jobs (auto-farm, base shifts) finish
    "always_sleep_after_wake": False,    # app woke the PC -> sleep again after the job even if someone used it
}


def get() -> dict:
    try:
        saved = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    return {k: saved.get(k, v) for k, v in DEFAULTS.items()}


def update(use_potions: bool | None = None, potion_max: int | None = None,
           close_emulator_after_auto: bool | None = None,
           always_sleep_after_wake: bool | None = None) -> dict:
    s = get()
    if always_sleep_after_wake is not None:
        s["always_sleep_after_wake"] = bool(always_sleep_after_wake)
    if close_emulator_after_auto is not None:
        s["close_emulator_after_auto"] = bool(close_emulator_after_auto)
    if use_potions is not None:
        s["use_potions"] = bool(use_potions)
    if potion_max is not None:
        s["potion_max"] = max(1, min(99, int(potion_max)))
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(s), encoding="utf-8")
    return s


def potions_for_job() -> int:
    """MAA's `medicine` value for a farming job right now."""
    s = get()
    return s["potion_max"] if s["use_potions"] else 0
