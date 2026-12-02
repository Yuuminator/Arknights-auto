"""[ADD-ON] Official Arknights wallpapers from the Yostar fan kit (https://arknights.global/fankit).

They're never shipped with the app: the fan kit's terms don't allow passing the artwork on.
Each PC downloads the ones its user picks, straight from Yostar, into data/wallpapers/
(not in git). Title and artist are kept and shown with each one.
"""
from __future__ import annotations

import io
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "data" / "wallpapers"
META = DIR / "wallpapers.json"
GALLERY = "https://arknights.global/api/resource/gallery/list"
IMAGE_HOSTS = {"webusstatic.yo-star.com"}        # only download images from Yostar's own server
MAX_W = 2560
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ArknightsAutoDaily"}

_cache: dict[tuple[int, int], tuple[float, dict]] = {}


def _get(url: str, timeout: float = 30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _ok_image(url: str) -> bool:
    u = urllib.parse.urlparse(url or "")
    return u.scheme == "https" and u.hostname in IMAGE_HOSTS


def fankit(page: int = 1, size: int = 12) -> dict:
    """One page of the fan kit's wallpapers: {count, rows: [{id, title, author, small, full}]}."""
    page, size = max(1, int(page)), max(1, min(30, int(size)))
    hit = _cache.get((page, size))
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    d = json.loads(_get(f"{GALLERY}?index={page}&size={size}", 20))
    if d.get("code") != 0:
        raise RuntimeError(d.get("message") or "the fan kit didn't answer")
    rows = [{"id": int(r["id"]), "title": r.get("title") or "", "author": r.get("author") or "",
             "small": r.get("smallImage") or "", "full": r.get("image1") or ""}
            for r in d["data"]["rows"] if _ok_image(r.get("image1"))]
    out = {"count": d["data"]["count"], "page": page, "size": size, "rows": rows}
    _cache[(page, size)] = (time.time(), out)
    return out


def _meta() -> dict:
    try:
        return json.loads(META.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_meta(m: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    META.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")


def local() -> list[dict]:
    """Wallpapers downloaded on this PC, newest first."""
    m = _meta()
    out = []
    for key, v in m.items():
        if (DIR / v["file"]).exists():
            out.append({"id": int(key), **v, "url": f"/mywallpapers/{v['file']}"})
    return sorted(out, key=lambda x: -x.get("added", 0))


def download(item_id: int, url: str, title: str = "", author: str = "") -> dict:
    if not _ok_image(url):
        raise ValueError("Only images from the official Arknights site can be downloaded.")
    from PIL import Image          # loaded here, so the panel still starts if Pillow is missing
    im = Image.open(io.BytesIO(_get(url, 90)))
    im = im.convert("RGB")
    if im.width > MAX_W:
        im = im.resize((MAX_W, round(im.height * MAX_W / im.width)), Image.LANCZOS)
    DIR.mkdir(parents=True, exist_ok=True)
    name = f"fankit-{int(item_id)}.webp"
    im.save(DIR / name, "WEBP", quality=86, method=5)
    m = _meta()
    m[str(int(item_id))] = {"file": name, "title": re.sub(r"\s+", " ", title)[:120], "author": author[:80],
                            "tall": im.height > im.width, "w": im.width, "h": im.height, "added": time.time()}
    _save_meta(m)
    return next(x for x in local() if x["id"] == int(item_id))


def remove(item_id: int) -> bool:
    m = _meta()
    v = m.pop(str(int(item_id)), None)
    if not v:
        return False
    (DIR / v["file"]).unlink(missing_ok=True)
    _save_meta(m)
    return True
