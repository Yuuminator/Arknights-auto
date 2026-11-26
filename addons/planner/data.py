"""[ADD-ON] Downloads and caches the data the planner needs, into .\\data (D: drive).

- Global (EN) game data tables: community data-mines, newest first:
    ArknightsAssets/ArknightsGamedata (en)        - kept up to date
    Kengxxiao/ArknightsGameData_YoStar (en_US)    - backup; stopped updating Nov 2025
- Drop rates for the Global server: Penguin Statistics (penguin-stats.io)

    python -m addons.planner.data          # download / refresh everything
"""
from __future__ import annotations

import json
import time
import urllib.request
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
GAME_DIR = DATA / "gamedata"
PENGUIN_DIR = DATA / "penguin"

GAME_URLS = [
    "https://raw.githubusercontent.com/ArknightsAssets/ArknightsGamedata/master/en/gamedata/excel/{}.json",
    "https://raw.githubusercontent.com/Kengxxiao/ArknightsGameData_YoStar/main/en_US/gamedata/excel/{}.json",
]
GAME_FILES = ["character_table", "item_table", "building_data", "uniequip_table",
              "gamedata_const", "skill_table"]
GAME_MAX_AGE = 3 * 86400          # tables change with game patches

PENGUIN_URLS = {
    "matrix": "https://penguin-stats.io/PenguinStats/api/v2/result/matrix?server=US",
    "stages": "https://penguin-stats.io/PenguinStats/api/v2/stages?server=US",
}
PENGUIN_MAX_AGE = 12 * 3600


def _fetch(urls: str | list[str], dest: Path, max_age: float, force: bool = False) -> Path:
    """Download to dest from the first source that works; keep the old copy if all fail."""
    fresh = dest.exists() and time.time() - dest.stat().st_mtime < max_age
    if fresh and not force:
        return dest
    last = None
    for url in [urls] if isinstance(urls, str) else urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ak-auto-daily-planner"})
            with urllib.request.urlopen(req, timeout=90) as r:
                raw = r.read()
            json.loads(raw)                   # validate before replacing the cache
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(raw)
            tmp.replace(dest)
            return dest
        except Exception as e:
            last = e
    if not dest.exists():
        raise RuntimeError(f"Couldn't download {dest.name}: {last}")
    return dest


def _game_urls(name: str) -> list[str]:
    return [u.format(name) for u in GAME_URLS]


def refresh(force: bool = False) -> None:
    for name in GAME_FILES:
        _fetch(_game_urls(name), GAME_DIR / f"{name}.json", GAME_MAX_AGE, force)
    for name, url in PENGUIN_URLS.items():
        _fetch(url, PENGUIN_DIR / f"{name}.json", PENGUIN_MAX_AGE, force)
    load.cache_clear()


@lru_cache(maxsize=None)
def load(name: str):
    """load('character_table') / load('matrix') ..."""
    if name in PENGUIN_URLS:
        path = _fetch(PENGUIN_URLS[name], PENGUIN_DIR / f"{name}.json", PENGUIN_MAX_AGE)
    else:
        path = _fetch(_game_urls(name), GAME_DIR / f"{name}.json", GAME_MAX_AGE)
    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    t = time.time()
    refresh(force=True)
    size = sum(p.stat().st_size for p in DATA.rglob("*.json")) / 1e6
    print(f"planner data ready ({size:.0f} MB, {time.time() - t:.0f}s)")
