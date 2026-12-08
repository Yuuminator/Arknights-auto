"""[ADD-ON] Base shift plan: the grid you fill in on the panel's Base tab.

Stored in data/base/plan.json. `export_maa()` turns it into MAA's custom base plan
(Infrast mode 10000; https://docs.maa.plus/en-us/protocol/base-scheduling-schema.html),
written to config/maa/infrast/my_rotation.json:
  - one MAA "plan" per shift (row), picked with plan_index when that shift runs
  - every room you don't fill for a shift is exported as {"skip": true}, so MAA never
    rearranges it with its own picks
  - operator names are written in Simplified Chinese, which MAA requires on every client
"""
from __future__ import annotations

import copy
import json
import time
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILE = ROOT / "data" / "base" / "plan.json"
MAA_FILE = ROOT / "config" / "maa" / "infrast" / "my_rotation.json"
BATTLE_DATA = ROOT / "tools" / "maa-data" / "resource" / "battle_data.json"

# room type -> (MAA plan key, MAA facility name, default label, max slots)
ROOM_TYPES = {
    "control":     ("control", "Control", "CC", 5),
    "meeting":     ("meeting", "Reception", "RR", 2),
    "processing":  ("processing", "Processing", "WS", 1),
    "hire":        ("hire", "Office", "HR", 1),
    "training":    ("training", "Training", "TR", 2),
    "dormitory":   ("dormitory", "Dorm", "DORM", 5),
    "manufacture": ("manufacture", "Mfg", "FAC", 3),
    "trading":     ("trading", "Trade", "TP", 3),
    "power":       ("power", "Power", "PP", 1),
}
PRODUCTS = {
    "manufacture": ["Battle Record", "Pure Gold", "Originium Shard", "Dualchip"],
    "trading": ["LMD", "Orundum"],
}
FAC_ORDER = ["control", "meeting", "processing", "hire", "training",
             "manufacture", "trading", "power", "dormitory"]


def _room(rid, rtype, label=None, slots=None, product=None, skip=False):
    _, _, default_label, max_slots = ROOM_TYPES[rtype]
    r = {"id": rid, "type": rtype, "label": label or default_label,
         "slots": slots or max_slots, "skip": skip}
    if rtype in PRODUCTS:
        r["product"] = product or PRODUCTS[rtype][0]
    return r


def default_plan() -> dict:
    """Same rooms and shifts as the rotation sheet the user shared (edit freely)."""
    rooms = [
        _room("cc", "control"),
        _room("rr", "meeting"),
        _room("ws", "processing", skip=True),
        _room("hr", "hire"),
        _room("tr", "training", skip=True),
        _room("dorm1", "dormitory", "DORM", 5),
        _room("fac1", "manufacture", "FAC EXP", 3, "Battle Record"),
        _room("fac2", "manufacture", "FAC EXP", 2, "Battle Record"),
        _room("fac3", "manufacture", "FAC GOLD", 3, "Pure Gold"),
        _room("fac4", "manufacture", "FAC GOLD", 2, "Pure Gold"),
        _room("fac5", "manufacture", "FAC GOLD", 2, "Pure Gold"),
        _room("tp1", "trading", "TP", 3, "LMD"),
        _room("tp2", "trading", "TP", 2, "LMD"),
        _room("pp1", "power", "PP"),
        _room("pp2", "power", "PP"),
        _room("pp3", "power", "PP"),
    ]
    n = 6
    return {
        "version": 1,
        "rooms": rooms,
        "shifts": [str(i + 1) for i in range(n)],
        "interval_hours": 12,
        "cells": {r["id"]: [[None] * r["slots"] for _ in range(n)] for r in rooms},
        "fiammetta": [{"target": None, "order": "pre"} for _ in range(n)],
        "state": {"current": None, "last_switch": None},
        "auto": False,
    }


# ------------------------------------------------------------------------------ storage
def load() -> dict:
    try:
        return normalize(json.loads(FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return normalize(default_plan())    # fill in everything (e.g. shift lengths) like a saved plan


def save(plan: dict) -> dict:
    plan = normalize(plan)
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(plan), encoding="utf-8")
    tmp.replace(FILE)
    return plan


def normalize(plan: dict) -> dict:
    """Fix up shapes after edits: every room has one row per shift with `slots` cells."""
    p = copy.deepcopy(plan)
    n = max(1, len(p.get("shifts") or []))
    p["shifts"] = [str(i + 1) for i in range(n)]        # shifts are simply 1, 2, 3 ... (= Formation 1, 2, 3)
    rooms = []
    for r in p.get("rooms", []):
        if r.get("type") not in ROOM_TYPES:
            continue
        max_slots = ROOM_TYPES[r["type"]][3]
        r["slots"] = max(1, min(max_slots, int(r.get("slots") or max_slots)))
        r["skip"] = bool(r.get("skip"))
        if r["type"] in PRODUCTS and r.get("product") not in PRODUCTS[r["type"]]:
            r["product"] = PRODUCTS[r["type"]][0]
        rooms.append(r)
    p["rooms"] = rooms
    cells = p.get("cells") or {}
    p["cells"] = {}
    for r in rooms:
        rows = cells.get(r["id"]) or []
        fixed = []
        for s in range(n):
            row = list(rows[s]) if s < len(rows) else [None] * r["slots"]
            fixed.append((row + [None] * r["slots"])[:r["slots"]])
        p["cells"][r["id"]] = fixed
    fi = list(p.get("fiammetta") or [])
    p["fiammetta"] = [(fi[s] if s < len(fi) and isinstance(fi[s], dict) else {"target": None, "order": "pre"})
                      for s in range(n)]
    for f in p["fiammetta"]:
        f["order"] = "post" if f.get("order") == "post" else "pre"
    p["interval_hours"] = max(1, int(p.get("interval_hours") or 12))
    # how long each shift stays before the next one (hours); default = the old fixed interval
    hrs = list(p.get("shift_hours") or [])
    p["shift_hours"] = [_hours(hrs[s] if s < len(hrs) else None, p["interval_hours"]) for s in range(n)]
    st = p.get("state") or {}
    cur = st.get("current")
    p["state"] = {"current": cur if isinstance(cur, int) and 0 <= cur < n else None,
                  "last_switch": st.get("last_switch"), "last_attempt": st.get("last_attempt"),
                  "fails": int(st.get("fails") or 0)}
    p["auto"] = bool(p.get("auto"))
    p["formations"] = bool(p.get("formations"))
    fm = p.get("formations_made")                    # room id -> what its formations were made from
    p["formations_made"] = fm if isinstance(fm, dict) else {}
    p["sleep_between"] = bool(p.get("sleep_between"))
    try:
        p["sleep_idle_minutes"] = max(1, min(120, int(p.get("sleep_idle_minutes") or 10)))
    except (TypeError, ValueError):
        p["sleep_idle_minutes"] = 10
    ids = {r["id"] for r in rooms if r["type"] in ("manufacture", "trading")}
    p["drones_room"] = p.get("drones_room") if p.get("drones_room") in ids else None
    p["version"] = 1
    return p


# ------------------------------------------------------------------------------ names
@lru_cache(maxsize=1)
def _names() -> dict[str, dict]:
    try:
        return json.loads(BATTLE_DATA.read_text(encoding="utf-8"))["chars"]
    except (OSError, ValueError, KeyError):
        return {}


def zh_name(cid: str) -> str | None:
    """MAA needs Simplified Chinese names in base plans, even on the Global client."""
    return (_names().get(cid) or {}).get("name")


# ------------------------------------------------------------------------------ checks
def problems(plan: dict) -> list[str]:
    """Things that would make MAA's shift change fail or do something odd."""
    out = []
    names = {}
    try:
        from addons.planner.costs import operators
        names = {cid: c["name"] for cid, c in operators().items()}
    except Exception:
        pass
    for s, label in enumerate(plan["shifts"]):
        seen: dict[str, str] = {}
        for r in plan["rooms"]:
            for cid in plan["cells"][r["id"]][s]:
                if not cid:
                    continue
                if cid in seen:
                    out.append(f"Shift {label}: {names.get(cid, cid)} is in both {seen[cid]} and {r['label']}.")
                seen[cid] = r["label"]
                if not zh_name(cid):
                    out.append(f"Shift {label}: MAA doesn't know {names.get(cid, cid)} yet.")
    if plan.get("formations") and len(plan["shifts"]) > 3:
        out.append(f"In-game formations: the game keeps only 3 per room, but the plan has "
                   f"{len(plan['shifts'])} shifts. Use 3 shifts or turn formations off.")
    return out


def used_types(plan: dict) -> list[str]:
    """MAA facility names for room types that have something to do in some shift."""
    types = []
    for t in FAC_ORDER:
        for r in plan["rooms"]:
            if r["type"] == t and not r["skip"] and any(any(row) for row in plan["cells"][r["id"]]):
                types.append(ROOM_TYPES[t][1])
                break
    return types


# ------------------------------------------------------------------------------ MAA export
def rest_ops(plan: dict) -> bool:
    """Dorms are filled by the game's own Rest Ops button instead of one by one."""
    return plan.get("rest_ops", True)


def _room_json(plan: dict, r: dict, s: int) -> dict:
    ops = [zh_name(c) for c in plan["cells"][r["id"]][s] if c]
    ops = [o for o in ops if o]
    if formations(plan):
        from .formations import TAPPER_TYPES
        if r["type"] in TAPPER_TYPES:
            return {"skip": True}             # switched by formation; MAA only restocks / drones
    if r["skip"] or not ops:
        return {"skip": True}                 # never let MAA pick operators itself
    if r["type"] == "dormitory" and rest_ops(plan):
        return {"skip": True}                 # Rest Ops fills the dorms afterwards
    if r["type"] == "training":
        a, b = plan["cells"][r["id"]][s][0], (plan["cells"][r["id"]][s] + [None])[1]
        d = {}
        if a and zh_name(a):
            d["operatorsA"] = [zh_name(a)]
        if b and zh_name(b):
            d["operatorsB"] = [zh_name(b)]
        return d or {"skip": True}
    d = {"operators": ops, "sort": True, "autofill": False}
    if r["type"] in PRODUCTS:
        d["product"] = r["product"]
    return d


def drones(plan: dict) -> dict | None:
    """The room the drones go to: {room, type, index (1-based among its type), label, product}."""
    rid = plan.get("drones_room")
    for t in ("manufacture", "trading"):
        same = [r for r in plan["rooms"] if r["type"] == t]
        for i, r in enumerate(same):
            if r["id"] == rid:
                return {"room": rid, "type": t, "index": i + 1, "label": r["label"],
                        "product": r.get("product"), "num": i + 1, "total": len(same)}
    return None


def shard_rooms(plan: dict) -> list[dict]:
    """Factories set to make Originium Shards: MAA tops up their materials (replenish)."""
    return [r for r in plan["rooms"] if r["type"] == "manufacture" and not r["skip"]
            and r.get("product") == "Originium Shard"]


def _restock_room(plan: dict, r: dict, s: int) -> dict:
    if r not in shard_rooms(plan):
        return {"skip": True}
    ops = [o for o in (zh_name(c) for c in plan["cells"][r["id"]][s] if c) if o]
    if not ops:
        return {"skip": True}               # nobody planned there this shift: can't restock
    return {"operators": ops, "sort": True, "autofill": False, "product": "Originium Shard"}


def _trim(rooms: list[dict]) -> list[dict]:
    """Drop the skipped rooms at the end of a list: MaaCore stops at the end of the list
    instead of opening each of those rooms just to skip it (e.g. Gold factories in the
    restock pass). Keeps at least one entry."""
    while len(rooms) > 1 and rooms[-1] == {"skip": True}:
        rooms = rooms[:-1]
    return rooms


def export_maa(plan: dict | None = None) -> Path:
    plan = normalize(plan or load())
    plans = []
    for s, label in enumerate(plan["shifts"]):
        rooms: dict[str, list] = {}
        for t in FAC_ORDER:
            key = ROOM_TYPES[t][0]
            same = [r for r in plan["rooms"] if r["type"] == t]
            if same:
                rooms[key] = [_room_json(plan, r, s) for r in same]
        f = plan["fiammetta"][s]
        entry = {"name": f"Shift {label}", "description": "Made on the Auto Daily panel (Base tab)",
                 "rooms": rooms}
        if f.get("target") and zh_name(f["target"]):
            entry["Fiammetta"] = {"enable": True, "target": zh_name(f["target"]), "order": f["order"]}
        else:
            entry["Fiammetta"] = {"enable": False}
        d = drones(plan)
        entry["drones"] = ({"enable": True, "room": d["type"], "index": d["index"], "rule": "all", "order": "pre"}
                           if d else {"enable": False})
        plans.append(entry)
    # "restock only" entries (index = shifts + shift): every room skipped, no Fiammetta, no
    # drones - MAA just walks the factories and tops up Shard materials BEFORE drones are used
    # MaaCore v6.23 only reads a factory's product (which is what triggers the restock) in rooms
    # it does NOT skip - so Shard factories get this shift's operators here (the same people
    # their formation gives them); every other room is skipped.
    for s_, label in enumerate(plan["shifts"]):
        rooms = {}
        for t in FAC_ORDER:
            same = [r for r in plan["rooms"] if r["type"] == t]
            if same:
                rooms[ROOM_TYPES[t][0]] = _trim([_restock_room(plan, r, s_) for r in same])
        plans.append({"name": f"Shift {label} - restock", "description": "Restock Originium Shard materials only",
                      "rooms": rooms, "Fiammetta": {"enable": False}, "drones": {"enable": False}})
    doc = {"title": "My rotation", "description": "Exported by Arknights Auto Daily", "plans": plans}
    MAA_FILE.parent.mkdir(parents=True, exist_ok=True)
    MAA_FILE.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return MAA_FILE


def order_steps(plan: dict, shift: int) -> list[dict]:
    """What MAA will do for one shift, in order - built from the same rules as the export,
    so the Base tab shows exactly what will run. Seconds are rough, from real runs."""
    plan = normalize(plan)
    steps: list[dict] = [{"kind": "start", "title": "Open the game", "ops": [], "secs": 5}]
    if shard_rooms(plan):
        names = ", ".join(r["label"] for r in shard_rooms(plan))
        steps.append({"kind": "restock", "room": "manufacture", "label": "Factories",
                      "title": f"Restock Originium Shard materials to max first ({names})", "ops": [], "secs": 30})
    fia = plan["fiammetta"][shift]
    target = fia.get("target") if fia.get("target") and zh_name(fia["target"]) else None
    first_dorm = next((r for r in plan["rooms"] if r["type"] == "dormitory"), None)
    fia_steps = []
    if target and first_dorm:
        fia_steps = [
            {"kind": "fiammetta", "room": "dormitory", "label": first_dorm["label"],
             "title": "Fiammetta swap 1/2: empty the dorm down to the target", "ops": [target], "secs": 30},
            {"kind": "fiammetta", "room": "dormitory", "label": first_dorm["label"],
             "title": "Fiammetta swap 2/2: target, then Fiammetta → morale swapped", "ops": [target, "char_300_phenxi"],
             "secs": 30},
        ]
    steps += _visit_steps(plan, None, shift)       # drones before Fiammetta (see _drones_first)
    if fia.get("order") != "post":
        steps += fia_steps
    if formations(plan):
        return steps + _formation_order(plan, shift, fia_steps if fia.get("order") == "post" else [])
    for t in FAC_ORDER:
        same = [r for r in plan["rooms"] if r["type"] == t]
        for i, r in enumerate(same):
            ops = [c for c in plan["cells"][r["id"]][shift] if c]
            js = _room_json(plan, r, shift)
            if js.get("skip"):
                why = ("room set to Skip" if r["skip"] else
                       "filled by Rest Ops" if t == "dormitory" and rest_ops(plan) and ops else
                       "empty in this shift - left as it is")
                steps.append({"kind": "skip", "room": t, "label": r["label"], "num": i + 1, "total": len(same),
                              "title": why, "ops": [], "secs": 0})
            else:
                extra = f" · {r['product']}" if r.get("product") else ""
                steps.append({"kind": "room", "room": t, "label": r["label"], "num": i + 1, "total": len(same),
                              "title": f"Put operators in{extra}", "ops": ops, "secs": 25})
        steps += _visit_steps(plan, t, shift)
    if fia.get("order") == "post":
        steps += fia_steps
    if rest_ops(plan):
        steps.append({"kind": "restops", "room": "dormitory", "label": "Rest Zones",
                      "title": "Tap Rest Ops: the game fills free dorm beds with tired operators",
                      "ops": [], "secs": 15})
    return steps


def mark_room_made(room_id: str, sig: str | None) -> None:
    """Remember that "Create formations" filled this room's formations (from `sig`).
    sig=None: forget it (its formations were deleted)."""
    p = load()
    if sig is None:
        p["formations_made"].pop(room_id, None)
    else:
        p["formations_made"][room_id] = sig
    save(p)


def formations_ready(plan: dict) -> bool:
    """Every formation room's formations were made from the plan as it is now."""
    from .formation_maker import missing, rooms_to_make
    return bool(rooms_to_make(plan)) and not missing(plan)


def formations(plan: dict) -> bool:
    """Work rooms switch with the game's saved formations instead of MAA placing operators."""
    return bool(plan.get("formations", False))


def _drones_first(plan: dict, shift: int) -> bool:
    """Fiammetta 'before' + drones: MAA uses the drones in a quick visit before her swap."""
    f = plan["fiammetta"][shift]
    return bool(f.get("target") and zh_name(f["target"]) and f.get("order") != "post")


def _visit_steps(plan: dict, t: str, shift: int = 0) -> list[dict]:
    """Drones while MAA walks through this room type (operators untouched)."""
    out = []
    d = drones(plan)
    if d and (d["type"] == t if t else True) and (t is None) == _drones_first(plan, shift):
        out.append({"kind": "drones", "room": d["type"], "label": d["label"], "num": d["num"], "total": d["total"],
                    "title": f"Use all drones here (speeds up {d['product'] or 'production'})", "ops": [], "secs": 10})
    return out


def _formation_order(plan: dict, shift: int, post_fia: list[dict]) -> list[dict]:
    """Order card with in-game formations: MAA rooms first, then one tap per room."""
    from . import formations as fm
    steps = []
    for t in FAC_ORDER:                      # rooms without formations: MAA, as before
        if t in fm.TAPPER_TYPES:
            steps += _visit_steps(plan, t, shift)    # MAA only uses drones there
            continue
        if t == "dormitory" and rest_ops(plan):
            continue
        same = [r for r in plan["rooms"] if r["type"] == t]
        for i, r in enumerate(same):
            ops = [c for c in plan["cells"][r["id"]][shift] if c]
            if _room_json(plan, r, shift).get("skip"):
                why = "room set to Skip" if r["skip"] else "empty in this shift - left as it is"
                steps.append({"kind": "skip", "room": t, "label": r["label"], "num": i + 1, "total": len(same),
                              "title": why, "ops": [], "secs": 0})
            else:
                steps.append({"kind": "room", "room": t, "label": r["label"], "num": i + 1, "total": len(same),
                              "title": "Put operators in (MAA - no formations for this room)", "ops": ops,
                              "secs": 25})
    steps += post_fia                         # MAA's part (incl. Fiammetta) runs before the taps
    steps.append({"kind": "formations", "room": None, "label": "Overview",
                  "title": "Open Overview → Control Center → Edit (formation screen)", "ops": [], "secs": 8})
    for a in fm.actions(plan, shift):
        if a["type"] not in fm.TAPPER_TYPES:
            continue
        if a["formation"]:
            steps.append({"kind": "formation", "room": a["type"], "label": a["label"],
                          "title": f"Tap Formation {a['formation']} ⇄ (skipped if already in place)",
                          "ops": a["ops"], "secs": 4})
        else:
            steps.append({"kind": "skip", "room": a["type"], "label": a["label"], "title": a["why"],
                          "ops": [], "secs": 2})
    if rest_ops(plan):
        steps.append({"kind": "restops", "room": "dormitory", "label": "Rest Zones",
                      "title": "Tap Rest Ops: the game fills free dorm beds with tired operators",
                      "ops": [], "secs": 15})
    return steps


def shift_tasks(plan: dict, shift: int) -> list[dict]:
    """MAA tasks for one shift: the shift change, then (optionally) Rest Ops.
    With formations: MAA does Fiammetta + rooms without formations, then our tapper
    switches the formations, then Rest Ops."""
    first = [t for t in [restock_task(plan, shift)] if t]
    if formations(plan):
        from . import formations as fm
        tasks = first
        t = infrast_task(plan, shift)
        if t["params"]["facility"]:
            tasks.append(t)
        tasks += [{"name": "Back to the base", "type": "Custom", "params": {"task_names": ["InfrastBegin"]}},
                  fm.step(plan, shift)]
        if rest_ops(plan):
            tasks.append({"name": "Rest Ops", "type": "Custom", "params": {"task_names": ["AkRestOpsBegin"]}})
        return tasks
    tasks = first + [infrast_task(plan, shift)]
    if rest_ops(plan):
        tasks += [
            {"name": "Back to the base", "type": "Custom", "params": {"task_names": ["InfrastBegin"]}},
            {"name": "Rest Ops", "type": "Custom", "params": {"task_names": ["AkRestOpsBegin"]}},
        ]
    return tasks


def infrast_task(plan: dict, shift: int) -> dict:
    """The MAA task that applies one shift."""
    facility = used_types(plan)
    fia = plan["fiammetta"][shift].get("target")
    if rest_ops(plan) and not fia:
        facility = [f for f in facility if f != "Dorm"]     # dorms are left to Rest Ops
    if formations(plan):
        from .formations import TAPPER_TYPES
        tapped = {ROOM_TYPES[t][1] for t in TAPPER_TYPES}
        facility = [f for f in facility if f not in tapped]  # those rooms switch by formation
    # MAA has to walk the factories / trading posts to use the drones (rooms marked skip keep
    # their operators). Not when Fiammetta goes first: then MaaCore already makes its own quick
    # drones-only visit at the start, and walking every factory again did nothing but tap.
    d = drones(plan)
    if d and not _drones_first(plan, shift):
        if d["type"] == "manufacture" and "Mfg" not in facility:
            facility.append("Mfg")
        if d["type"] == "trading" and "Trade" not in facility:
            facility.append("Trade")
    facility.sort(key=lambda f: [ROOM_TYPES[t][1] for t in FAC_ORDER].index(f))
    return {"name": f"Base shift {plan['shifts'][shift]}", "type": "Infrast", "params": {
        "mode": 10000,
        "filename": str(MAA_FILE),
        "plan_index": shift,
        "facility": facility,
        "drones": "_NotUse",
        "threshold": 0.3,
        "replenish": False,             # restocking is its own pass first (restock_task)
        "dorm_notstationed_enabled": False,
        "dorm_trust_enabled": False,
    }}


def restock_task(plan: dict, shift: int) -> dict | None:
    """First pass of a shift: walk the factories, restock Shard materials, touch nothing else."""
    if not shard_rooms(plan):
        return None
    return {"name": "Restock Shard factories", "type": "Infrast", "params": {
        "mode": 10000, "filename": str(MAA_FILE), "plan_index": len(plan["shifts"]) + shift,
        "facility": ["Mfg"], "drones": "_NotUse", "threshold": 0.3, "replenish": True,
        "dorm_notstationed_enabled": False, "dorm_trust_enabled": False}}


def mark_switched(shift: int) -> None:
    p = load()
    p["state"] = {"current": shift, "last_switch": time.time(), "last_attempt": time.time(), "fails": 0}
    save(p)


def mark_attempt() -> None:
    p = load()
    p["state"]["last_attempt"] = time.time()
    save(p)


def mark_failed() -> int:
    """A shift failed even after its quick retry. Returns how many times in a row."""
    p = load()
    p["state"]["fails"] = int(p["state"].get("fails") or 0) + 1
    save(p)
    return p["state"]["fails"]


# after a failed shift, try again after 15 min, then 30, then every hour (not a full shift later)
RETRY_MINUTES = (15, 30, 60)


def retry_delay(fails: int) -> int:
    """Seconds to wait before trying a failed shift again."""
    return RETRY_MINUTES[min(fails, len(RETRY_MINUTES)) - 1] * 60


def _hours(v, default: int) -> int:
    try:
        return max(1, min(72, int(v)))
    except (TypeError, ValueError):
        return default


def shift_length(plan: dict, shift: int | None) -> int:
    """Hours shift `shift` stays before the next one (None = nothing applied yet)."""
    hrs = plan.get("shift_hours") or []
    if shift is None or not 0 <= shift < len(hrs):
        return int(plan.get("interval_hours") or 12)
    return hrs[shift]


def next_shift(plan: dict) -> int:
    cur = plan["state"]["current"]
    return 0 if cur is None else (cur + 1) % len(plan["shifts"])
