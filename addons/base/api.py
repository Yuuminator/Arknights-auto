"""[ADD-ON] Base tab endpoints + the shift runner / auto-rotation."""
from __future__ import annotations

import asyncio
import threading
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from server.maa.tasks import start_up

from . import plan as bp
from .sleeper import SLEEPER, wake_timers_allowed

router = APIRouter(prefix="/api/base")
_runner = None          # set by server.app (avoids a circular import)
# "Create formations" (formation_maker.py) is switched off until it's reliable on every PC.
# The code stays; set this to True (and bring back the Base tab button) to work on it again.
FORMATION_MAKER = False
wake_sources: list = []  # other things the PC should wake for (e.g. auto-farm): fn() -> epoch | None


def attach(runner) -> None:
    global _runner
    _runner = runner
    SLEEPER.log = lambda text, level="INFO": runner._say(text, level)
    SLEEPER.start_monitor()
    threading.Thread(target=_auto_loop, daemon=True, name="base-auto").start()


@router.get("/plan")
def get_plan():
    p = bp.load()
    return {"plan": p, "problems": bp.problems(p), "room_types": {
        t: {"label": v[2], "max_slots": v[3], "products": bp.PRODUCTS.get(t)} for t, v in bp.ROOM_TYPES.items()},
        "sleep": _sleep_info(p)}


def _sleep_info(p: dict) -> dict:
    return {"wake_timers": wake_timers_allowed() if p.get("sleep_between") else None,
            "next_wake": SLEEPER.scheduled, "counting": SLEEPER.counting}


class PlanBody(BaseModel):
    plan: dict


@router.put("/plan")
def put_plan(body: PlanBody, source: str = "panel"):
    p = bp.save(body.plan)
    bp.export_maa(p)
    if source != "panel" and _runner:
        # changed from outside this page (e.g. filled in for you): open Base tabs reload
        _runner._emit({"type": "base"})
    return {"plan": p, "problems": bp.problems(p)}


@router.post("/reset")
def reset():
    p = bp.save(bp.default_plan())
    return {"plan": p, "problems": []}


@router.get("/operators")
async def operators():
    """Every operator for the picker, owned ones first (from MAA's operator scan)."""
    def work():
        from addons.planner import inventory
        from addons.planner.costs import operators as ops, rarity_index
        owned = inventory._read().get("operators", {}).get("owned", {})
        out = [{"id": cid, "name": c["name"], "stars": rarity_index(c) + 1,
                "class": c.get("profession", "").title(), "owned": cid in owned,
                "maa": bool(bp.zh_name(cid))}
               for cid, c in ops().items()]
        # Safety net: operators MAA knows (its list updates with `maa hot-update`) but the
        # game-data download doesn't have yet. Only ones with an English name, i.e. on Global.
        known = {o["id"] for o in out}
        for cid, c in bp._names().items():
            if (cid.startswith("char_") and cid not in known and c.get("name_en")
                    and c.get("profession") not in ("TOKEN", "TRAP") and c.get("rarity")):
                out.append({"id": cid, "name": c["name_en"], "stars": int(c["rarity"]),
                            "class": c.get("profession", "").title(), "owned": cid in owned, "maa": True})
        # base-skill tags for the picker's room / effect filters
        from .skills import EFFECTS, operator_tags
        tags = operator_tags(owned)
        empty = {"rooms": [], "effects": [], "rooms_now": [], "effects_now": []}
        for o in out:
            o.update(tags.get(o["id"], empty))
        out.sort(key=lambda o: (not o["owned"], o["name"].lower()))
        return out, [{"key": k, "label": label} for k, label, _ in EFFECTS]
    ops_, effects = await asyncio.to_thread(work)
    return {"operators": ops_, "effects": effects}


@router.get("/skills/{cid}")
async def skills(cid: str):
    """Base skills for the hover card; marks the version your operator has (from the scan)."""
    from addons.planner import inventory
    from .skills import skills_for
    if not cid.startswith("char_") or len(cid) > 64:
        raise HTTPException(404)
    owned = inventory.owned_operator(cid)
    return {"id": cid, "owned": owned, "skills": await asyncio.to_thread(skills_for, cid, owned)}


# ------------------------------------------------------------------------------ running shifts
def queue_shift(shift: int | None = None, source: str = "panel", retry: bool = False) -> dict:
    p = bp.load()
    if shift is None:
        shift = bp.next_shift(p)
    if not 0 <= shift < len(p["shifts"]):
        raise ValueError(f"There's no shift {shift + 1}.")
    if not bp.used_types(p):
        raise ValueError("The base plan is empty. Fill in the Base tab first.")
    bad = bp.problems(p)
    if bad:
        raise ValueError("Fix the base plan first: " + bad[0])
    bp.export_maa(p)
    bp.mark_attempt()          # auto-rotate waits a full interval after any attempt
    label = f"Base: shift {p['shifts'][shift]}" + (" (retry)" if retry else "")

    def done(job):
        if job.state == "done":
            bp.mark_switched(shift)
            _runner._say(f"Base switched to shift {p['shifts'][shift]}.")
            _runner._emit({"type": "base"})
            _maybe_sleep()
        elif job.state == "failed" and not retry:
            # stuck or failed (usually emulator lag): try once more right away with a fresh
            # emulator, instead of waiting for the next interval. Not after you press Stop.
            _runner._say(f"Base shift {p['shifts'][shift]} didn't finish ({job.message}). "
                         "Retrying once with a restarted emulator.", "WARN")
            try:
                queue_shift(shift, source=job.source, retry=True)
            except ValueError as e:
                _runner._say(f"Couldn't retry: {e}", "WARN")
        elif job.state == "failed":
            fails = bp.mark_failed()
            wait = bp.retry_delay(fails) // 60
            _runner._say(f"Base shift {p['shifts'][shift]} failed again ({job.message}). "
                         f"Auto-rotate tries again in {wait} min.", "ERROR")
            _sync_wake(bp.load())       # so Windows wakes the PC for the retry
            _maybe_sleep()

    first = []
    if bp.formations(p):
        from .formations import tidy_step
        first = [tidy_step()]
    job = _runner.submit("base", source=source, label=label, on_done=done,
                         task_list=[*first, start_up(), *bp.shift_tasks(p, shift)],
                         restart_emulator=retry)
    return {"job": job.public(), "shift": shift, "label": p["shifts"][shift]}


class ShiftBody(BaseModel):
    shift: int | None = None     # 0-based row; None = next shift


@router.post("/run")
def run(body: ShiftBody):
    try:
        return queue_shift(body.shift)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/order")
def order(shift: int = 0):
    """The steps MAA will take for a shift, for the Base tab's 'Order' card."""
    p = bp.load()
    shift = max(0, min(len(p["shifts"]) - 1, shift))
    steps = bp.order_steps(p, shift)
    return {"shift": shift, "label": p["shifts"][shift], "steps": steps,
            "minutes": round(sum(s["secs"] for s in steps) / 60, 1)}


class MarkBody(BaseModel):
    shift: int
    auto: bool = True     # also turn auto-rotate on, so it continues from the next shift


@router.post("/mark")
def mark_done(body: MarkBody):
    """You set this shift in the game yourself: record it as done now, so auto-rotate
    does the NEXT shift one interval from now (instead of redoing this one)."""
    p = bp.load()
    if not 0 <= body.shift < len(p["shifts"]):
        raise HTTPException(400, "No such shift.")
    bp.mark_switched(body.shift)
    p = bp.load()
    if body.auto and not p["auto"]:
        p["auto"] = True
        p = bp.save(p)
    nxt = (body.shift + 1) % len(p["shifts"])
    when = time.strftime("%a %H:%M", time.localtime(p["state"]["last_switch"] + bp.shift_length(p, body.shift) * 3600))
    msg = (f"Marked shift {p['shifts'][body.shift]} as done. "
           + (f"Auto-rotate will do shift {p['shifts'][nxt]} around {when}." if p["auto"]
              else f"Next is shift {p['shifts'][nxt]} (auto-rotate is off)."))
    if _runner:
        _runner._say(msg)
        _runner._emit({"type": "base"})
    return {"plan": p, "message": msg}


class RestOpsBody(BaseModel):
    rest_ops: bool


@router.post("/rest-ops")
def set_rest_ops(body: RestOpsBody):
    p = bp.load()
    p["rest_ops"] = body.rest_ops
    p = bp.save(p)
    bp.export_maa(p)
    return {"plan": p}


class FormationsBody(BaseModel):
    formations: bool


@router.post("/formations")
def set_formations(body: FormationsBody):
    p = bp.load()
    p["formations"] = body.formations
    p = bp.save(p)
    bp.export_maa(p)
    return {"plan": p, "problems": bp.problems(p)}


class CreateBody(BaseModel):
    rooms: list[str] | None = None   # room ids; None = every room that switches by formation


@router.post("/formations/create")
def create_formations(body: CreateBody):
    """One-time setup: fill the game's formations (presets) from this plan. Per room it deletes
    the old formations, then MAA picks each shift's operators into Formation 1, 2, 3. Doesn't
    change who is in the rooms right now."""
    if not FORMATION_MAKER:
        raise HTTPException(400, "Create formations is turned off for now. Save the formations in the game by hand.")
    from . import formation_maker as fmk
    p = bp.load()
    todo = fmk.missing(p) or fmk.rooms_to_make(p)   # rooms not made yet (or all again)
    if body.rooms:
        todo = fmk.rooms_to_make(p)
        todo = [t for t in todo if t["room"]["id"] in body.rooms]
    if not todo:
        raise HTTPException(400, "Nothing to make: put operators in the rooms first.")
    n = sum(1 for t in todo for s in t["shifts"] if s)
    job = _runner.submit("formations", label=f"Create formations ({len(todo)} room{'s' if len(todo) > 1 else ''})",
                         task_list=[fm_tidy(), start_up(),
                                    {"name": "Back to the base", "type": "Custom",
                                     "params": {"task_names": ["InfrastBegin"]}},
                                    fmk.step(p, {t["room"]["id"] for t in todo})],
                         timeout=15 * 60 + n * 3 * 60)
    return {"job": job.public(), "rooms": [t["room"]["label"] for t in todo], "formations": n}


def fm_tidy() -> dict:
    from .formations import tidy_step
    return tidy_step()


@router.post("/formations/check")
def check_formations(body: ShiftBody):
    """Look-only: open the game, go to the formation screen and report what a shift
    would tap. Swaps nothing."""
    from . import formations as fm
    p = bp.load()
    shift = bp.next_shift(p) if body.shift is None else body.shift
    if not 0 <= shift < len(p["shifts"]):
        raise HTTPException(400, "No such shift.")
    if shift >= fm.MAX_FORMATIONS:
        raise HTTPException(400, f"The game only keeps {fm.MAX_FORMATIONS} formations per room.")
    job = _runner.submit("base", label=f"Check formations for shift {p['shifts'][shift]} (look only)",
                         task_list=[fm.tidy_step(), start_up(),
                                    {"name": "Back to the base", "type": "Custom",
                                     "params": {"task_names": ["InfrastBegin"]}},
                                    fm.step(p, shift, dry=True)])
    return {"job": job.public(), "shift": shift}


class DronesBody(BaseModel):
    room: str | None = None      # a factory / trading post id, or None = don't use drones


@router.post("/drones")
def set_drones(body: DronesBody):
    p = bp.load()
    p["drones_room"] = body.room
    p = bp.save(p)
    if body.room and p["drones_room"] != body.room:
        raise HTTPException(400, "Drones can only go to a factory or trading post.")
    bp.export_maa(p)
    return {"plan": p}


class SleepBody(BaseModel):
    sleep_between: bool
    idle_minutes: int | None = None


@router.post("/sleep")
def set_sleep(body: SleepBody):
    """Sleep between shifts: Windows wakes the PC for each shift, and it goes back to sleep
    afterwards - but only if the app woke it and nobody is using it."""
    p = bp.load()
    p["sleep_between"] = body.sleep_between
    if body.idle_minutes is not None:
        p["sleep_idle_minutes"] = body.idle_minutes
    p = bp.save(p)
    _sync_wake(p)
    msg = ("Sleep between shifts on: the PC wakes for each shift and sleeps again if nobody is using it."
           if p["sleep_between"] else "Sleep between shifts off: the PC stays awake while auto-rotate is on.")
    if _runner:
        _runner._say(msg)
    return {"plan": p, "sleep": _sleep_info(p), "message": msg}


@router.post("/sleep/cancel")
def cancel_sleep():
    return {"cancelled": SLEEPER.cancel()}


def _busy() -> bool:
    if _runner is None:
        return False
    st = _runner.status()
    return bool(st["current"] or st["queue"])


def _maybe_sleep() -> None:
    p = bp.load()
    sleep_after(p["sleep_between"], p["sleep_idle_minutes"])


def sleep_after(enabled: bool, idle_minutes: int) -> None:
    """After an automatic job (base shift, auto-farm): move the wake-up to the next thing due,
    then go back to sleep if `enabled` - only if the app woke the PC and nobody is using it."""
    if _runner is None:
        return
    _sync_wake(bp.load())
    try:
        from server import settings
        force = settings.get()["always_sleep_after_wake"]
    except Exception:
        force = False
    SLEEPER.after_shift({"sleep_between": enabled, "sleep_idle_minutes": idle_minutes, "force": force}, _busy,
                        lambda text, level="INFO": _runner._say(text, level), _runner._emit)


def _next_wake(p: dict) -> float | None:
    """The earliest thing to wake the PC for: the next base shift (if "Sleep between shifts"
    is on) or another wake source (each returns None unless it wants a wake-up)."""
    times = [_next_due(p) if p["sleep_between"] else None]
    for fn in wake_sources:
        try:
            times.append(fn())
        except Exception:
            pass
    times = [t for t in times if t]
    return min(times) if times else None


KEEP_AWAKE_BEFORE = 5 * 60   # hold the PC awake from 5 min before a scheduled run...
KEEP_AWAKE_AFTER = 10 * 60   # ...until it starts (or at most 10 min late, so it can't stay up forever)


def run_due_soon(p: dict, now: float) -> bool:
    """True when something the app wakes the PC for (base shift, auto-farm) is due within
    the next few minutes, so the PC must not fall back asleep before the job starts."""
    w = _next_wake(p)
    return w is not None and -KEEP_AWAKE_AFTER <= w - now <= KEEP_AWAKE_BEFORE


def _sync_wake(p: dict) -> None:
    w = _next_wake(p)
    SLEEPER.ensure(w, w is not None)


def _next_due(p: dict) -> float | None:
    if not p["auto"]:
        return None
    return due_at(p) or time.time()


class AutoBody(BaseModel):
    auto: bool


@router.post("/auto")
def set_auto(body: AutoBody):
    p = bp.load()
    p["auto"] = body.auto
    p = bp.save(p)
    _runner._say("Base auto-rotation " + ("on: each shift runs for its set length while the panel is running."
                                           if body.auto else "off."))
    return {"plan": p}


def due_at(p: dict) -> float | None:
    """When the next shift is due (None = right away: nothing tried yet).
    Normally a full shift length after the last try. After a shift that failed (even after its
    quick retry), much sooner: 15 min, then 30, then every hour, until it works."""
    st = p["state"]
    last = max(st["last_switch"] or 0, st.get("last_attempt") or 0)
    if not last:
        return None
    fails = int(st.get("fails") or 0)
    if fails:
        return (st.get("last_attempt") or last) + bp.retry_delay(fails)
    return last + bp.shift_length(p, st["current"]) * 3600


def is_due(p: dict, now: float) -> bool:
    at = due_at(p)
    return at is None or now >= at


def pause_auto(reason: str) -> None:
    """Turn auto-rotation off (e.g. when you press Stop) so it can't restart MAA."""
    p = bp.load()
    if p["auto"]:
        p["auto"] = False
        bp.save(p)
        if _runner:
            _runner._say(f"Base auto-rotation turned off ({reason}). Turn it back on in the Base tab.", "WARN")
            _runner._emit({"type": "base"})


def _keep_awake(on: bool) -> None:
    """While auto-rotation is on, ask Windows not to go to sleep (the screen may still
    turn off). Sleep would pause the panel, so shifts would wait until the PC wakes."""
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(
            ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0))
    except Exception:
        pass


def _auto_loop() -> None:
    """Every minute: if auto-rotation is on and a shift is due, queue the next one.
    'Due' counts from the last attempt too, so a shift that failed or was stopped is
    NOT retried every minute - it waits for the next interval (15/30/60 min after a failure)."""
    while True:
        time.sleep(60)
        try:
            p = bp.load()
            # stay awake while auto-rotate is on - unless "sleep between shifts" is on, then
            # only while a job runs (Windows' wake task brings the PC back for each shift)
            # ...and also when a scheduled run is about to start: Windows puts a PC woken by a
            # timer back to sleep after ~2 min idle, which beat the 2-min-early wake-up.
            _keep_awake((bool(p["auto"]) and (not p["sleep_between"] or _busy()))
                        or run_due_soon(p, time.time()))
            _sync_wake(p)
            if not p["auto"] or _runner is None:
                continue
            due = is_due(p, time.time())
            busy = any(j["kind"] == "base" for j in
                       ([_runner.status()["current"]] if _runner.status()["current"] else [])
                       + _runner.status()["queue"])
            if due and not busy:
                queue_shift(None, source="auto")
        except Exception as e:  # keep the loop alive
            if _runner:
                _runner._say(f"Base auto-rotation: {e}", "WARN")
