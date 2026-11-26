"""[ADD-ON] What an operator upgrade costs, from the Global game data tables.

Costs come back as {item_id: count}. Two pseudo-items are used:
  "EXP"  - character EXP (paid with Battle Records)
  "4001" - LMD (the game's own item id)
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from .data import load

EXP = "EXP"
LMD = "4001"
EXP_ITEMS = {"2001": 200, "2002": 400, "2003": 1000, "2004": 2000}   # Battle Records


@dataclass
class State:
    elite: int = 0
    level: int = 1
    skill_level: int = 1                  # shared skill level 1-7
    masteries: list[int] = field(default_factory=lambda: [0, 0, 0])   # per skill, 0-3
    modules: dict[str, int] = field(default_factory=dict)             # uniequip id -> 0-3

    @classmethod
    def from_dict(cls, d: dict | None) -> "State":
        d = d or {}
        return cls(int(d.get("elite", 0)), int(d.get("level", 1)), int(d.get("skill_level", 1)),
                   [int(x) for x in (d.get("masteries") or [0, 0, 0])][:3] + [0] * (3 - len(d.get("masteries") or [0, 0, 0])),
                   {k: int(v) for k, v in (d.get("modules") or {}).items()})


def rarity_index(char: dict) -> int:
    """0 for 1-star ... 5 for 6-star (data says 'TIER_6' in new versions, 5 in old)."""
    r = char["rarity"]
    return int(r.split("_")[1]) - 1 if isinstance(r, str) else int(r)


def operators() -> dict[str, dict]:
    """Playable operators: id -> character_table entry."""
    return {cid: c for cid, c in load("character_table").items()
            if cid.startswith("char_") and not c.get("isNotObtainable")
            and c.get("profession") not in ("TOKEN", "TRAP")}


def find_operator(query: str, limit: int = 8) -> list[dict]:
    q = query.strip().lower().replace("’", "'")
    if not q:
        return []
    scored = []
    for cid, c in operators().items():
        name = c["name"].lower()
        if name == q:
            s = 0
        elif name.startswith(q):
            s = 1
        elif q in name:
            s = 2
        else:
            continue
        scored.append((s, -rarity_index(c), c["name"], cid))
    return [summary(cid) for *_, cid in sorted(scored)[:limit]]


def modules_of(cid: str) -> list[dict]:
    u = load("uniequip_table")
    out = []
    for eid in u.get("charEquip", {}).get(cid, []):
        e = u["equipDict"][eid]
        if e.get("itemCost"):             # the default "original" module has no cost
            out.append({"id": eid, "name": e["uniEquipName"], "type": e.get("typeIcon", "").upper()})
    return out


def summary(cid: str) -> dict:
    c = load("character_table")[cid]
    skills = load("skill_table")
    names = []
    for s in c.get("skills", []):
        sk = skills.get(s.get("skillId") or "", {})
        lv = (sk.get("levels") or [{}])[0]
        names.append(lv.get("name") or s.get("skillId") or "Skill")
    r = rarity_index(c)
    return {"id": cid, "name": c["name"], "stars": r + 1, "class": c.get("profession", "").title(),
            "max_elite": len(c["phases"]) - 1,
            "max_levels": [p["maxLevel"] for p in c["phases"]],
            "skills": names, "max_skill_level": 1 + len(c.get("allSkillLvlup", [])),
            "modules": modules_of(cid)}


def _add(total: Counter, costs: list[dict] | None, times: int = 1) -> None:
    for x in costs or []:
        total[x["id"]] += x["count"] * times


def _level_costs(phase: int, start: int, end: int, total: Counter) -> None:
    g = load("gamedata_const")
    for lv in range(start, end):          # cost to go from lv to lv+1
        total[EXP] += g["characterExpMap"][phase][lv - 1]
        total[LMD] += g["characterUpgradeCostMap"][phase][lv - 1]


def upgrade_cost(cid: str, cur: State, tgt: State) -> Counter:
    c = load("character_table")[cid]
    g = load("gamedata_const")
    r = rarity_index(c)
    total: Counter = Counter()
    max_lv = [p["maxLevel"] for p in c["phases"]]
    tgt_elite = min(tgt.elite, len(max_lv) - 1)

    # ---- levels and elite promotions
    elite, level = cur.elite, cur.level
    if (tgt_elite, tgt.level) > (elite, level):
        while elite < tgt_elite:
            _level_costs(elite, level, max_lv[elite], total)
            elite += 1
            _add(total, c["phases"][elite].get("evolveCost"))
            total[LMD] += max(0, g["evolveGoldCost"][r][elite - 1])
            level = 1
        _level_costs(elite, level, min(tgt.level, max_lv[elite]), total)

    # ---- shared skill levels (1 -> 7)
    lvlups = c.get("allSkillLvlup", [])
    for i in range(max(cur.skill_level, 1) - 1, min(tgt.skill_level, len(lvlups) + 1) - 1):
        _add(total, lvlups[i]["lvlUpCost"])

    # ---- masteries
    for s, sk in enumerate(c.get("skills", [])):
        conds = sk.get("levelUpCostCond", [])
        a = cur.masteries[s] if s < len(cur.masteries) else 0
        b = tgt.masteries[s] if s < len(tgt.masteries) else 0
        for m in range(a, min(b, len(conds))):
            _add(total, conds[m]["levelUpCost"])

    # ---- modules
    equip = load("uniequip_table")["equipDict"]
    for eid, want in tgt.modules.items():
        have = cur.modules.get(eid, 0)
        costs = equip.get(eid, {}).get("itemCost") or {}
        for lvl in range(have + 1, want + 1):
            _add(total, costs.get(str(lvl)))

    return Counter({k: v for k, v in total.items() if v > 0})


def item_name(iid: str) -> str:
    if iid == EXP:
        return "EXP"
    it = load("item_table")["items"].get(iid)
    return it["name"] if it else iid


def item_tier(iid: str) -> int:
    it = load("item_table")["items"].get(iid)
    if not it:
        return 0
    r = it["rarity"]
    return int(r.split("_")[1]) if isinstance(r, str) else int(r) + 1
