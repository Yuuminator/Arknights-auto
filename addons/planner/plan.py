"""[ADD-ON] Turns an upgrade cost into a shopping list and a farming plan.

1. Subtract what's in the depot (MAA scan).
2. For each missing material, from the highest tier down: craft it in the Workshop
   if that's cheaper in sanity than farming it, otherwise farm it.
3. Farm each item on the stage with the lowest sanity per item (Penguin Statistics,
   Global server), only on stages MAA can go to: main story, resource stages, and the
   currently open event stages from MAA's list.

This is a simple greedy plan, not a full optimizer like the community planner sites;
it gets you close and keeps the explanation readable.
"""
from __future__ import annotations

import math
import time
from collections import Counter
from functools import lru_cache

from server.maa import events

from .costs import EXP, EXP_ITEMS, LMD, item_name, item_tier
from .data import load

MIN_SAMPLES = 150        # ignore drop rates with fewer runs than this
CRAFT_TYPES = ("F_EVOLVE", "F_SKILL", "F_ASC")


# ------------------------------------------------------------------------------ stages
def _now_ms() -> float:
    return time.time() * 1000


@lru_cache(maxsize=1)
def _stages_cached(bucket: int) -> dict[str, dict]:
    """stageId -> {code, ap, kind} for stages that are open now on Global and MAA can reach."""
    event_codes = events.all_event_codes()
    now = _now_ms()
    out = {}
    for s in load("stages"):
        ex = (s.get("existence") or {}).get("US", {})
        if not ex.get("exist") or not s.get("apCost") or not s.get("code"):
            continue
        if ex.get("openTime") and ex["openTime"] > now:
            continue
        if ex.get("closeTime") and ex["closeTime"] < now:
            continue
        sid, code, kind = s["stageId"], s["code"], s.get("stageType")
        if "tough" in sid or sid.endswith("#f#") or "#" in sid:     # hard / challenge modes
            continue
        if kind in ("MAIN", "SUB", "DAILY"):
            pass
        elif kind == "ACTIVITY" and code.upper() in event_codes:
            pass
        else:
            continue
        out[sid] = {"code": code, "ap": s["apCost"], "kind": kind}
    return out


def stages() -> dict[str, dict]:
    return _stages_cached(int(time.time() // 3600))


@lru_cache(maxsize=1)
def _drops_cached(bucket: int) -> dict[str, list[tuple[str, float]]]:
    """itemId -> [(stageId, items per run)] using current, well-sampled data."""
    ok = stages()
    out: dict[str, list[tuple[str, float]]] = {}
    for row in load("matrix")["matrix"]:
        if row.get("end") or row["stageId"] not in ok or row["times"] < MIN_SAMPLES:
            continue
        rate = row["quantity"] / row["times"]
        if rate > 0:
            out.setdefault(row["itemId"], []).append((row["stageId"], rate))
    return out


def drops() -> dict[str, list[tuple[str, float]]]:
    return _drops_cached(int(time.time() // 3600))


def best_stage(item: str) -> tuple[str, float, float] | None:
    """(stageId, items per run, sanity per item) with the lowest sanity per item."""
    best = None
    for sid, rate in drops().get(item, []):
        cost = stages()[sid]["ap"] / rate
        if best is None or cost < best[2]:
            best = (sid, rate, cost)
    return best


def best_value_stage(values: dict[str, float]) -> tuple[str, float] | None:
    """Best stage for a resource made of several items (EXP from records, LMD): (stageId, amount/run)."""
    per_run: dict[str, float] = {}
    for iid, v in values.items():
        for sid, rate in drops().get(iid, []):
            per_run[sid] = per_run.get(sid, 0) + rate * v
    if not per_run:
        return None
    sid = min(per_run, key=lambda s: stages()[s]["ap"] / per_run[s])
    return sid, per_run[sid]


# ------------------------------------------------------------------------------ crafting
@lru_cache(maxsize=1)
def recipes() -> dict[str, dict]:
    """itemId -> {costs: {id: n}, lmd, where} from the Workshop (materials, skill
    summaries) and the Factory (Dualchips: 2 Chip Packs + 1 Chip Catalyst)."""
    b = load("building_data")
    out = {}
    for f in b["workshopFormulas"].values():
        if f.get("formulaType") in CRAFT_TYPES and f.get("count") == 1:
            out[f["itemId"]] = {"costs": {c["id"]: c["count"] for c in f["costs"]},
                                "lmd": f.get("goldCost", 0), "where": "Workshop"}
    for f in b.get("manufactFormulas", {}).values():
        if f.get("formulaType") == "F_ASC" and f.get("count") == 1 and f["itemId"] not in out:
            out[f["itemId"]] = {"costs": {c["id"]: c["count"] for c in f["costs"]},
                                "lmd": 0, "where": "Factory"}
    return out


LMD_SANITY = 36 / 7500          # CE-6: ~7,500 LMD for 36 sanity


@lru_cache(maxsize=4096)
def sanity_value(item: str) -> float:
    """Cheapest way to get one: farm it or craft it (recursively)."""
    farm = best_stage(item)
    farm_cost = farm[2] if farm else math.inf
    r = recipes().get(item)
    if not r:
        return farm_cost
    craft_cost = r["lmd"] * LMD_SANITY + sum(sanity_value(c) * n for c, n in r["costs"].items())
    return min(farm_cost, craft_cost)


def should_craft(item: str) -> bool:
    r = recipes().get(item)
    if not r:
        return False
    farm = best_stage(item)
    craft_cost = r["lmd"] * LMD_SANITY + sum(sanity_value(c) * n for c, n in r["costs"].items())
    return farm is None or craft_cost < farm[2] * 0.98


# ------------------------------------------------------------------------------ plan
def make_plan(need: Counter, have: dict[str, int]) -> dict:
    need = Counter(need)
    stock = Counter({k: int(v) for k, v in have.items()})
    rows: dict[str, dict] = {}
    craft: Counter = Counter()
    farm: Counter = Counter()

    def row(iid: str) -> dict:
        return rows.setdefault(iid, {"id": iid, "name": item_name(iid), "tier": item_tier(iid),
                                     "need": 0, "have": int(have.get(iid, 0)),
                                     "craft": 0, "farm": 0, "how": ""})

    # Materials, highest tier first, so crafting adds to lower tiers before they're settled
    mats = [i for i in need if i not in (EXP, LMD)]
    pending = sorted(mats, key=lambda i: -item_tier(i))
    while pending:
        iid = pending.pop(0)
        r = row(iid)
        r["need"] = need[iid]
        use = min(stock[iid], need[iid])
        stock[iid] -= use
        short = need[iid] - use - craft[iid] - farm[iid]
        if short <= 0:
            continue
        if should_craft(iid):
            craft[iid] += short
            rec = recipes()[iid]
            need[LMD] += rec["lmd"] * short
            for c, n in rec["costs"].items():
                need[c] += n * short
                if c not in pending:
                    pending.append(c)
            pending.sort(key=lambda i: -item_tier(i))
        else:
            farm[iid] += short
    for iid in rows:
        rows[iid]["need"] = need[iid]
        rows[iid]["craft"] = craft[iid]
        rows[iid]["farm"] = farm[iid]
        where = recipes().get(iid, {}).get("where", "Workshop")
        rows[iid]["how"] = ("enough in depot" if not craft[iid] and not farm[iid] else
                            f"make in {where}" if craft[iid] and not farm[iid] else
                            "farm" if farm[iid] and best_stage(iid) else
                            "can't be farmed (shops / missions)" if farm[iid] else "make")

    # EXP: use Battle Records in stock first
    exp_short = 0
    if need[EXP]:
        stock_exp = sum(stock[i] * v for i, v in EXP_ITEMS.items())
        exp_short = max(0, need[EXP] - stock_exp)
    lmd_short = max(0, need[LMD] - stock[LMD]) if need[LMD] else 0

    # Group farming by stage
    by_stage: dict[str, dict] = {}

    def add_stage(sid: str, runs: int, target: dict | None, label: str):
        st = stages()[sid]
        s = by_stage.setdefault(sid, {"stage": st["code"], "kind": st["kind"], "ap": st["ap"],
                                      "runs": 0, "items": [], "drops": {}})
        s["runs"] = max(s["runs"], runs)
        s["items"].append(label)
        if target:
            s["drops"].update(target)

    unfarmable = []
    for iid, n in farm.items():
        b = best_stage(iid)
        if not b:
            unfarmable.append({"id": iid, "name": item_name(iid), "count": n})
            continue
        sid, rate, _ = b
        add_stage(sid, math.ceil(n / rate), {iid: n}, f"{item_name(iid)} ×{n}")
    if exp_short:
        b = best_value_stage(EXP_ITEMS)
        if b:
            add_stage(b[0], math.ceil(exp_short / b[1]), None, f"EXP {exp_short:,}")
    if lmd_short:
        b = best_value_stage({LMD: 1})
        if b:
            add_stage(b[0], math.ceil(lmd_short / b[1]), None, f"LMD {lmd_short:,}")

    plan_stages = sorted(by_stage.values(), key=lambda s: -s["runs"] * s["ap"])
    for s in plan_stages:
        s["sanity"] = s["runs"] * s["ap"]
    materials = sorted(rows.values(), key=lambda r: (-r["tier"], r["name"]))
    return {
        "materials": materials,
        "exp": {"need": need[EXP], "short": exp_short},
        "lmd": {"need": need[LMD], "have": int(have.get(LMD, 0)), "short": lmd_short},
        "stages": plan_stages,
        "unfarmable": unfarmable,
        "total_sanity": sum(s["sanity"] for s in plan_stages),
        "notes": [
            "Resource stages (CE, LS, CA, SK, AP, PR) are only open on certain days.",
            "Runs are estimates from Penguin Statistics drop rates.",
        ],
    }
