"""[ADD-ON] An operator's base (RIIC) skills from the Global game data, for hover cards."""
from __future__ import annotations

import html
import re

from addons.planner.data import load

ROOMS = {
    "CONTROL": "Control Center", "MANUFACTURE": "Factory", "TRADING": "Trading Post",
    "POWER": "Power Plant", "DORMITORY": "Dormitory", "MEETING": "Reception Room",
    "HIRE": "Office", "WORKSHOP": "Workshop", "TRAINING": "Training Room",
}
# room type -> CSS class used by the Base grid colours
ROOM_CSS = {
    "CONTROL": "control", "MANUFACTURE": "manufacture", "TRADING": "trading", "POWER": "power",
    "DORMITORY": "dormitory", "MEETING": "meeting", "HIRE": "hire", "WORKSHOP": "processing",
    "TRAINING": "training",
}
STYLE = {"cc.vup": "up", "cc.vdown": "down", "cc.kw": "kw", "cc.rem": "rem"}
TOKEN = re.compile(r"<([@$])([^>]+)>|</>")


def rich(text: str) -> str:
    """Game markup -> safe HTML: <@cc.vup>+10%</> -> <span class="up">+10%</span>."""
    out, stack, pos = [], [], 0
    for m in TOKEN.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        pos = m.end()
        if m.group(0) == "</>":
            if stack and stack.pop():
                out.append("</span>")
        elif m.group(1) == "@" and m.group(2) in STYLE:
            out.append(f'<span class="{STYLE[m.group(2)]}">')
            stack.append(True)
        else:
            stack.append(False)            # glossary links etc.: keep the text only
    out.append(html.escape(text[pos:]))
    out.extend("</span>" for s in stack if s)
    return "".join(out).replace("\n", "<br>")


# Effect filters for the operator picker: (key, label, pattern on the plain description)
EFFECTS = [
    ("morale", "☺ Morale", r"\bmorale\b"),
    ("productivity", "Productivity", r"productivity"),
    ("orders", "Orders", r"\border"),
    ("drones", "Drones", r"\bdrone"),
    ("storage", "Storage", r"capacity|storage|upper limit"),
    ("clues", "Clues", r"\bclue"),
    ("recruit", "Recruitment", r"recruit|contact"),
    ("training", "Training", r"training|specialization"),
    ("byproduct", "Byproducts", r"byproduct"),
]
_EFFECT_RE = [(k, re.compile(p, re.I)) for k, _, p in EFFECTS]


def _plain(text: str) -> str:
    return TOKEN.sub("", text)


def operator_tags(owned_all: dict | None = None) -> dict[str, dict]:
    """cid -> {rooms, effects, rooms_now, effects_now} for every operator with base skills.
    *_now only counts skill versions the operator has unlocked (needs the operator scan)."""
    b = load("building_data")
    owned_all = owned_all or {}
    out = {}
    for cid, ch in b.get("chars", {}).items():
        own = owned_all.get(cid)
        tags = {"rooms": set(), "effects": set(), "rooms_now": set(), "effects_now": set()}
        for bc in ch.get("buffChar", []):
            for d in bc.get("buffData", []):
                bf = b["buffs"].get(d["buffId"])
                if not bf:
                    continue
                room = ROOM_CSS.get(bf["roomType"])
                text = _plain(bf["description"])
                effects = {k for k, rx in _EFFECT_RE if rx.search(text)}
                if bf.get("buffCategory") == "RECOVERY":
                    effects.add("morale")
                tags["rooms"].add(room)
                tags["effects"] |= effects
                need = (_phase(d["cond"].get("phase")), d["cond"].get("level", 1))
                if own and need <= (own.get("elite", 0), own.get("level", 1)):
                    tags["rooms_now"].add(room)
                    tags["effects_now"] |= effects
        out[cid] = {k: sorted(x for x in v if x) for k, v in tags.items()}
    return out


def _phase(p: str) -> int:
    return int(str(p).rsplit("_", 1)[-1]) if p else 0


def skills_for(cid: str, owned: dict | None = None) -> list[dict]:
    """[{slot, options:[{name, room, room_css, html, unlock, active}]}] - one slot per skill
    the operator has; options are its upgrades (e.g. E0 version, then E2 version)."""
    b = load("building_data")
    ch = b.get("chars", {}).get(cid)
    if not ch:
        return []
    elite, level = (owned or {}).get("elite"), (owned or {}).get("level", 1)
    slots = []
    for i, bc in enumerate(ch.get("buffChar", [])):
        opts = []
        for d in bc.get("buffData", []):
            bf = b["buffs"].get(d["buffId"])
            if not bf:
                continue
            ph, lv = _phase(d["cond"].get("phase")), d["cond"].get("level", 1)
            opts.append({"name": bf["buffName"], "room": ROOMS.get(bf["roomType"], bf["roomType"].title()),
                         "room_css": ROOM_CSS.get(bf["roomType"], ""), "html": rich(bf["description"]),
                         "unlock": f"E{ph}" + (f" Lv{lv}" if lv > 1 else ""),
                         "_need": (ph, lv), "active": False})
        if not opts:
            continue
        if elite is not None:
            have = [o for o in opts if o["_need"] <= (elite, level)]
            if have:
                have[-1]["active"] = True    # the best version this operator has unlocked
        for o in opts:
            o.pop("_need")
        slots.append({"slot": i + 1, "options": opts})
    return slots
