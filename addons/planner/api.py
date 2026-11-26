"""[ADD-ON] Planner endpoints for the control panel (mounted by server/app.py)."""
from __future__ import annotations

import asyncio
import json
import re
import time
import urllib.request
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import data, inventory
from .costs import State, find_operator, operators, summary, upgrade_cost
from .plan import make_plan

ROOT = Path(__file__).resolve().parents[2]
SAVED = ROOT / "data" / "plan.json"

router = APIRouter(prefix="/api/planner")


@router.get("/search")
async def search(q: str = ""):
    return {"results": await asyncio.to_thread(find_operator, q)}


@router.get("/operator/{cid}")
async def operator(cid: str):
    if cid not in await asyncio.to_thread(operators):
        raise HTTPException(404, "Unknown operator")
    s = await asyncio.to_thread(summary, cid)
    s["owned"] = inventory.owned_operator(cid)
    return s


IMAGE_DIR = ROOT / "data" / "images"
IMAGE_URLS = {
    # Community extraction of game assets; cached locally, never committed.
    "avatar": "https://raw.githubusercontent.com/yuanyan3060/ArknightsGameResource/main/avatar/{cid}.png",
    "portrait": "https://raw.githubusercontent.com/yuanyan3060/ArknightsGameResource/main/portrait/{cid}_1.png",
    "item": "https://raw.githubusercontent.com/yuanyan3060/ArknightsGameResource/main/item/{cid}.png",
}
ITEM_ID = re.compile(r"^[0-9A-Za-z_]{1,40}$")
CID = re.compile(r"^char_[0-9a-z_]+$")


def _get_image(kind: str, cid: str) -> Path | None:
    path = IMAGE_DIR / kind / f"{cid}.png"
    if path.exists():
        return path
    miss = path.with_suffix(".missing")
    if miss.exists() and time.time() - miss.stat().st_mtime < 86400:
        return None                       # don't hammer GitHub for images that don't exist
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        req = urllib.request.Request(IMAGE_URLS[kind].format(cid=cid),
                                     headers={"User-Agent": "ak-auto-daily-planner"})
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
        if not raw.startswith(b"\x89PNG"):
            raise ValueError("not a PNG")
        path.write_bytes(raw)
        return path
    except Exception:
        miss.touch()
        return None


def _item_icon(item_id: str) -> str | None:
    from .data import load
    it = load("item_table")["items"].get(item_id)
    return it and it.get("iconId")


@router.get("/image/{kind}/{cid}")
async def image(kind: str, cid: str):
    if kind == "item":
        # item id (e.g. 30074) -> its icon name in the game data (e.g. MTL_SL_ALCOHOL2)
        if not ITEM_ID.match(cid):
            raise HTTPException(404)
        cid = await asyncio.to_thread(_item_icon, cid)
        if not cid or not ITEM_ID.match(cid):
            raise HTTPException(404)
    elif kind not in IMAGE_URLS or not CID.match(cid):
        raise HTTPException(404)
    path = await asyncio.to_thread(_get_image, kind, cid)
    if not path:
        raise HTTPException(404, "No picture")
    return FileResponse(path, media_type="image/png",
                        headers={"Cache-Control": "private, max-age=2592000"})


@router.get("/inventory")
def inv():
    return inventory.info()


class ItemCount(BaseModel):
    item_id: str
    count: int


@router.post("/inventory/item")
def fix_item(body: ItemCount):
    inventory.set_manual(body.item_id, body.count)
    return {"ok": True}


@router.post("/refresh")
async def refresh():
    await asyncio.to_thread(data.refresh, True)
    return {"ok": True}


class PlanBody(BaseModel):
    id: str
    current: dict
    target: dict


@router.post("/plan")
async def plan(body: PlanBody):
    if body.id not in await asyncio.to_thread(operators):
        raise HTTPException(404, "Unknown operator")

    def work():
        need = upgrade_cost(body.id, State.from_dict(body.current), State.from_dict(body.target))
        p = make_plan(need, inventory.depot())
        p["operator"] = summary(body.id)
        p["current"], p["target"] = body.current, body.target
        p["inventory"] = inventory.info()
        p["created"] = time.time()
        return p

    p = await asyncio.to_thread(work)
    SAVED.parent.mkdir(parents=True, exist_ok=True)
    SAVED.write_text(json.dumps(p), encoding="utf-8")
    return p


@router.get("/saved")
def saved():
    try:
        return json.loads(SAVED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def saved_stages() -> list[dict]:
    return saved().get("stages", [])


def replan() -> dict | None:
    """Re-run the saved plan against the freshest scan: what's still missing?

    If the operator scan shows you already promoted/levelled past the plan's "Now",
    "Now" moves up too, so materials you already spent aren't farmed again.
    """
    p = saved()
    if not p.get("operator"):
        return None
    cid = p["operator"]["id"]
    cur = dict(p.get("current") or {})
    owned = inventory.owned_operator(cid)
    if owned and (owned["elite"], owned["level"]) > (cur.get("elite", 0), cur.get("level", 1)):
        cur["elite"], cur["level"] = owned["elite"], owned["level"]
    need = upgrade_cost(cid, State.from_dict(cur), State.from_dict(p["target"]))
    new = make_plan(need, inventory.depot())
    new.update(operator=summary(cid), current=cur, target=p["target"],
               inventory=inventory.info(), created=time.time())
    SAVED.write_text(json.dumps(new), encoding="utf-8")
    return new
