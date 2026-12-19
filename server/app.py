r"""[ADD-ON] Control panel server (PC + phone).

    .\start-server.ps1        # or: python -m server.app
Then open http://localhost:8000 on the PC, or http://<PC-IP>:8000 on your phone.
"""
from __future__ import annotations

import asyncio
import json
import socket
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from addons.base import api as base_api
from addons.emulator.emulators import get_emulator
from addons.emulator.mumu import EmulatorError
from addons.planner.api import router as planner_router
from addons.planner.api import replan, saved
from addons.planner.inventory import info as inventory_info
from server import auth, autofarm, progress, settings, wallpapers
from server.commands import parse, parse_many
from server.maa import core_update, events
from server.maa import tasks as task_builders
from server.maa.runner import get_runner

ROOT = Path(__file__).resolve().parents[1]
UI = Path(__file__).parent / "web"                 # the app page, built from app/ (npm run build)

app = FastAPI(title="Arknights Auto Daily", docs_url=None, redoc_url=None)


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception):
    """Any crash in a request: write it to logs/panel.log (with where it happened) and tell the app
    the real reason instead of a bare "HTTP 500"."""
    import traceback
    where = traceback.extract_tb(exc.__traceback__)[-1] if exc.__traceback__ else None
    at = f" ({Path(where.filename).name}:{where.lineno})" if where else ""
    msg = f"{type(exc).__name__}: {exc}"
    try:
        get_runner()._say(f"Error in {request.method} {request.url.path}: {msg}{at}", "ERROR")
    except Exception:
        pass
    return JSONResponse({"detail": msg}, status_code=500)
runner = get_runner()
app.include_router(planner_router)
app.include_router(base_api.router)
base_api.attach(runner)

# What's MAA and what's ours - shown in the panel's "About these features" sheet.
FEATURES = [
    {"name": "Open the game in the emulator", "source": "MAA"},
    {"name": "Farm stages (main, resource, event)", "source": "MAA"},
    {"name": "Event stage list", "source": "MAA", "note": "MAA's activity feed"},
    {"name": "Credit store & friend visits", "source": "MAA"},
    {"name": "Mission rewards & mail", "source": "MAA"},
    {"name": "Close the game", "source": "MAA"},
    {"name": "Start / stop MuMu Player", "source": "ADD-ON", "note": "MAA can't start the emulator"},
    {"name": "This control panel, job queue, PIN login", "source": "ADD-ON"},
    {"name": "Command box (\"farm 1-7 x3\")", "source": "ADD-ON"},
    {"name": "Daily scheduler with random delay", "source": "ADD-ON"},
    {"name": "Depot & operator scan", "source": "MAA", "note": "MAA's Depot and OperBox tasks"},
    {"name": "Operator planner (material math, craft vs farm, stage choice)", "source": "ADD-ON",
     "note": "Game data + Penguin Statistics drop rates"},
    {"name": "Farm for a plan (stops when the items are collected)", "source": "MAA",
     "note": "MAA's Fight task with drop targets, queued by the planner"},
    {"name": "Base rotation grid (your own shifts, operator picker, auto-rotate)", "source": "ADD-ON",
     "note": "Exported as an MAA custom base plan"},
    {"name": "Base: switch rooms with your in-game formations", "source": "ADD-ON",
     "note": "Taps Overview -> Edit -> Formation N, skips rooms that don't change"},
    {"name": "Base: Fiammetta swap, drones, Originium Shard restock", "source": "MAA"},
    {"name": "Recruitment (best tags, 9:00, Expedited Plans)", "source": "MAA",
     "note": "Top Operator slots are left for you"},
    {"name": "Recruitment report + Top Operator warning", "source": "ADD-ON"},
    {"name": "Annihilation", "source": "MAA"},
    {"name": "Sanity estimate + potion suggestion", "source": "ADD-ON",
     "note": "MAA's last reading + 1 per 6 minutes"},
    {"name": "Desktop app, wallpapers, dark/light mode, update button", "source": "ADD-ON",
     "note": "Tauri window around this panel"},
    {"name": "Base shift change (moves operators, Fiammetta swap)", "source": "MAA",
     "note": "MAA's Infrast task, custom plan mode; rooms you leave empty are skipped"},
]
PRESETS = [
    {"code": "1-7", "note": "Orirock Cube"},
    {"code": "CE-6", "note": "LMD"},
    {"code": "LS-6", "note": "Battle Records"},
    {"code": "SK-5", "note": "Base materials"},
    {"code": "AP-5", "note": "Tactical Delivery"},
    {"code": "CA-5", "note": "Skill Summaries"},
]


# ---------------------------------------------------------------------------- auth
def _client(req: Request | WebSocket) -> tuple[str, bool, bool]:
    host = req.client.host if req.client else ""
    local = auth.is_local(host, req.headers)
    ok = (local or auth.is_home_network(host, req.headers)
          or auth.valid_session(req.cookies.get(auth.COOKIE)))
    return host, local, ok


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    open_paths = ("/", "/api/me", "/api/login", "/manifest.webmanifest", "/favicon.svg")
    if path.startswith("/api/") and path not in open_paths:
        _, _, ok = _client(request)
        if not ok:
            return JSONResponse({"error": "login required"}, status_code=401)
    response = await call_next(request)
    # Make browsers re-check the panel's own files after an update (they still reuse
    # unchanged ones via ETag), so nobody runs a stale script after a new version.
    if path == "/" or path.endswith((".js", ".css", ".html", ".webmanifest")):
        response.headers["Cache-Control"] = "no-cache"
    return response


class LoginBody(BaseModel):
    pin: str


@app.get("/api/me")
def me(request: Request):
    _, local, ok = _client(request)
    return {"authed": ok, "local": local, "pin_set": auth.pin_is_set()}


@app.post("/api/login")
def login(body: LoginBody, request: Request, response: Response):
    host, _, _ = _client(request)
    ok, msg = auth.check_pin(body.pin.strip(), host)
    if not ok:
        raise HTTPException(401, msg)
    response.set_cookie(auth.COOKIE, auth.new_session(), max_age=auth.SESSION_DAYS * 86400,
                        httponly=True, samesite="strict")
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    auth.end_session(request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.post("/api/pin")
def set_pin(body: LoginBody, request: Request):
    _, local, _ = _client(request)
    if not local:
        raise HTTPException(403, "The PIN can only be changed from the PC.")
    try:
        auth.set_pin(body.pin.strip())
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# ---------------------------------------------------------------------------- info
_emu_cache: dict = {"t": 0.0, "v": None}


def _emulator_status() -> dict:
    if time.time() - _emu_cache["t"] > 5:
        try:
            _emu_cache["v"] = get_emulator().status().as_dict()
        except EmulatorError as e:
            _emu_cache["v"] = {"error": str(e)}
        _emu_cache["t"] = time.time()
    return _emu_cache["v"]


def _lan_ips() -> list[str]:
    """The address phones on the same network should use (the one with the default route).
    A UDP 'connect' sends no packets; it only asks Windows which interface it would use,
    so WSL / VirtualBox adapters are skipped."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        return [] if ip.startswith("127.") else [ip]
    except OSError:
        return []
    finally:
        s.close()


@app.get("/api/status")
async def status():
    emu = await asyncio.to_thread(_emulator_status)
    return {"jobs": runner.status(), "emulator": emu, "log": list(runner.log)[-150:]}


@app.get("/api/info")
def info():
    s = auth.server_settings()
    return {"features": FEATURES, "presets": PRESETS, "lan_urls":
            [f"http://{ip}:{s['port']}" for ip in _lan_ips()],
            "home_network_trusted": s["trust_home_network"]}


@app.get("/api/events")
async def get_events(refresh: bool = False):
    try:
        return {"events": await asyncio.to_thread(events.open_events, None, refresh)}
    except Exception as e:
        return {"events": [], "error": str(e)}


# ---------------------------------------------------------------------------- actions
class RunBody(BaseModel):
    kind: str                 # farm | daily | rewards | startup | close
    stage: str = ""
    times: int | None = None
    source: str = "panel"
    extras: list[str] = []          # farm only: "annihilation" | "mall" | "award" (Farm card boxes)
    anni_times: int = 1
    no_farm: bool = False           # farm only: just do the ticked boxes (e.g. Annihilation, no stage)


@app.post("/api/run")
def run(body: RunBody):
    if body.kind not in ("farm", "daily", "rewards", "award", "mall", "annihilation", "startup", "close", "scan"):
        raise HTTPException(400, "unknown job")
    if body.times is not None and not (1 <= body.times <= 999):
        raise HTTPException(400, "times must be 1-999")
    potions = settings.potions_for_job() if body.kind in ("farm", "annihilation") else 0
    extras = [e for e in body.extras if e in task_builders.EXTRAS]
    if body.kind == "farm" and body.no_farm and not extras:
        raise HTTPException(400, "Pick a stage, or tick Annihilation / credit store / rewards.")
    if body.kind == "farm" and extras:
        stage = None if body.no_farm else body.stage.strip().upper()
        label, tasks = task_builders.farm_with_extras(stage, body.times, potions,
                                                      extras, max(1, min(10, body.anni_times)))
        job = runner.submit("farm", source=body.source, label=label, task_list=tasks)
        return {"job": job.public()}
    job = runner.submit(body.kind, body.stage.strip().upper(), body.times, source=body.source,
                        potions=potions)
    return {"job": job.public()}


# ---------------------------------------------------------------------------- recruitment
class RecruitBody(BaseModel):
    times: int = 4
    expedite: bool = True
    source: str = "panel"


@app.post("/api/recruit")
def recruit(body: RecruitBody):
    """[MAA] Recruit: best tags (5★ when possible), leaves Top Operator slots for you."""
    if not 1 <= body.times <= task_builders.RECRUIT_MAX:
        raise HTTPException(400, f"times must be 1-{task_builders.RECRUIT_MAX}")
    label, tasks = task_builders.recruit_job(body.times, body.expedite)
    job = runner.submit("recruit", source=body.source, label=label, task_list=tasks,
                        timeout=task_builders.recruit_timeout(body.times))
    return {"job": job.public()}


@app.get("/api/recruit/last")
def recruit_last():
    """What the last recruitment saw: tags per slot, picks, and any Top Operator warning."""
    return runner.recruit_report()


# ---------------------------------------------------------------------------- sanity
@app.get("/api/progress")
def get_progress():
    """[ADD-ON] Daily done today? Annihilation runs this week (through this app)."""
    from server import progress
    return progress.summary()


@app.get("/api/sanity")
def get_sanity():
    """[ADD-ON] Last sanity MAA read + an estimate for now (1 per 6 min)."""
    from server import sanity
    return sanity.estimate()


@app.get("/api/stage-cost")
async def stage_cost(code: str = ""):
    from server import sanity
    return {"code": code.strip().upper(), "ap": await asyncio.to_thread(sanity.stage_cost, code)}


# ---------------------------------------------------------------------------- setup check
@app.get("/api/setup-check")
async def setup_check():
    from server.setup_check import run_checks
    return await asyncio.to_thread(run_checks)


@app.post("/api/setup/fix-resolution")
async def setup_fix_resolution(request: Request):
    from server.setup_check import fix_resolution
    _, local, _ = _client(request)
    if not local:
        raise HTTPException(403, "Do this from the PC.")
    if runner.status()["current"]:
        raise HTTPException(409, "Wait until the current job finishes (or press Stop).")
    try:
        msg = await asyncio.to_thread(fix_resolution)
    except EmulatorError as e:
        raise HTTPException(400, str(e))
    _emu_cache["t"] = 0
    runner._say(msg)
    return {"message": msg}


# ---------------------------------------------------------------------------- settings
class SettingsBody(BaseModel):
    use_potions: bool | None = None
    potion_max: int | None = None
    close_emulator_after_auto: bool | None = None
    always_sleep_after_wake: bool | None = None


@app.get("/api/settings")
def get_settings():
    return settings.get()


@app.post("/api/settings")
def set_settings(body: SettingsBody):
    s = settings.update(body.use_potions, body.potion_max, body.close_emulator_after_auto,
                        body.always_sleep_after_wake)
    if body.always_sleep_after_wake is not None:
        runner._say("If the app woke the PC, it goes back to sleep after its job: "
                    + ("always, even if someone used it." if s["always_sleep_after_wake"]
                       else "only if nobody used it.") )
        return s
    if body.close_emulator_after_auto is not None:
        runner._say("Close MuMu after automatic runs: " + ("on" if s["close_emulator_after_auto"] else "off") + ".")
        return s
    runner._say("Sanity Potions: " + (f"on, up to {s['potion_max']} per farming job"
                                      if s["use_potions"] else "off") + ". Originite Prime: never.")
    return s


# ---------------------------------------------------------------------------- auto-farm
class AutoFarmBody(BaseModel):
    enabled: bool | None = None
    time: str | None = None
    stage: str | None = None
    mall: bool | None = None
    award: bool | None = None
    recruit: bool | None = None
    recruit_times: int | None = None
    recruit_expedite: bool | None = None
    potions_on: bool | None = None
    potions: int | None = None
    anni: bool | None = None
    sleep: bool | None = None
    sleep_idle_minutes: int | None = None


def queue_autofarm(s: dict) -> dict:
    """[ADD-ON schedule, MAA tasks] Today's auto-farm: stage until sanity runs out, then the
    credit store and rewards if ticked. Afterwards the PC may go back to sleep (Base tab
    "Sleep between shifts")."""
    extras = [k for k in ("mall", "award") if s.get(k)]
    # only its own potion setting: use exactly that many every run (farming until out uses them
    # all); off = no potions at all. (The Farm card's Sanity Potions switch is for jobs you start
    # yourself - it used to leak in here and an unticked auto-farm still used potions.)
    pots = int(s.get("potions") or 0) if s.get("potions_on") else 0
    label, tasks = task_builders.farm_with_extras(s["stage"], None, pots, extras)
    left = progress.summary()["annihilation"]["left"] if s.get("anni") else 0
    if left:
        # Annihilation before the stage: the weekly Orundum is worth the sanity most. Only the
        # runs still missing this week (Mon 04:00 reset), so it's usually all on the first day.
        # No potions here: the potion setting is for the stage farming after it.
        tasks.insert(1, task_builders.annihilation(left, 0))
        label = f"Annihilation ×{left} + {label}"
    if s.get("recruit", True):
        # recruitments right after the game opens: they don't need sanity, and they're done
        # before the rewards are claimed, so the daily "recruit" mission counts
        n = int(s.get("recruit_times") or 3)
        tasks.insert(1, task_builders.recruit(n, bool(s.get("recruit_expedite"))))
        label += f" + recruitment ×{n}"
    job = runner.submit("farm", source="auto", label=f"Auto-farm: {label}", task_list=tasks,
                        on_done=lambda j: base_api.sleep_after(s.get("sleep", False),
                                                                s.get("sleep_idle_minutes", 10)))
    return job.public()


base_api.wake_sources.append(autofarm.wake_at)


@app.get("/api/autofarm")
def get_autofarm():
    return autofarm.public()


@app.post("/api/autofarm")
def set_autofarm(body: AutoFarmBody):
    try:
        s = autofarm.update(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    pub = autofarm.public(s)
    if body.sleep is not None:
        runner._say("Auto-farm: " + ("Windows wakes the PC for it, and it goes back to sleep afterwards "
                                     "if nobody is using it." if s["sleep"] else "no sleep / wake-up."))
    if body.enabled is not None or body.time is not None:
        if s["enabled"]:
            when = time.strftime("%a %H:%M", time.localtime(pub["next_run"]))
            runner._say(f"Auto-farm on: {s['stage']} every day at {s['time']} (next: {when}).")
        elif body.enabled is False:
            runner._say("Auto-farm off.")
    runner._emit({"type": "autofarm"})
    return pub


# ---------------------------------------------------------------------------- planner farming
class PlanFarmBody(BaseModel):
    stage: str | None = None      # one stage from the saved plan, or None for all of them
    source: str = "panel"


def queue_farm_jobs(plan: dict, stage: str | None, source: str) -> list[dict]:
    """Queue MAA farming for a plan's stages (optionally just one)."""
    jobs = []
    potions = settings.potions_for_job()
    for s in plan.get("stages", []):
        if stage and s["stage"].upper() != stage.upper():
            continue
        if s.get("drops"):
            # MAA stops as soon as one of the drop targets is reached
            job = runner.submit("farm", s["stage"], None, drops=s["drops"], source=source,
                                potions=potions)
        else:
            job = runner.submit("farm", s["stage"], s["runs"], source=source,
                                potions=potions)                              # EXP / LMD
        jobs.append(job.public())
    return jobs


def queue_plan(stage: str | None, source: str) -> dict | None:
    """Scan the depot + operators with MAA, re-plan against that, then farm only what's
    still missing. Safe to press every day until the operator is done."""
    p = saved()
    if not p.get("operator"):
        return None
    if stage and not any(s["stage"].upper() == stage.upper() for s in p.get("stages", [])):
        return None
    name = p["operator"]["name"]

    def after_scan(job):
        fresh = (inventory_info().get("depot_updated") or 0) >= (job.started or 0)
        if job.state != "done" or not fresh:
            runner._say("The depot scan didn't finish, so nothing was farmed (to avoid "
                        "farming things you already have).", "WARN")
            return
        new = replan()
        if not new or not new["stages"]:
            runner._say(f"Plan for {name}: you have everything now - nothing left to farm. "
                        "Go upgrade them!")
            runner._emit({"type": "plan_done", "operator": name})
            return
        if stage and not any(s["stage"].upper() == stage.upper() for s in new["stages"]):
            runner._say(f"{stage} isn't needed any more for {name}.")
            return
        left = ", ".join(f"{s['stage']} ~{s['runs']} runs" for s in new["stages"]
                         if not stage or s["stage"].upper() == stage.upper())
        runner._say(f"Re-planned {name} from the fresh scan. Still to farm: {left}.")
        queue_farm_jobs(new, stage, source)
        runner._emit({"type": "plan_updated"})

    job = runner.submit("scan", source=source, label=f"Check depot for {name}'s plan",
                        on_done=after_scan)
    return {"operator": name, "job": job.public()}


@app.post("/api/planner/farm")
def planner_farm(body: PlanFarmBody):
    r = queue_plan(body.stage, body.source)
    if not r:
        raise HTTPException(404, "No saved plan (or that stage isn't in it). Make a plan first.")
    return r


def stop_jobs(reason: str) -> bool:
    """Stop everything. Auto-rotation is paused only if a base shift was stopped (so it
    can't start MAA again right away); stopping e.g. a recruitment leaves it on."""
    base_hit = "base" in runner.active_kinds()
    stopped = runner.stop()
    if base_hit:
        base_api.pause_auto(reason)
    return stopped


@app.post("/api/stop")
def stop():
    return {"stopped": stop_jobs("you stopped a base shift")}


class CommandBody(BaseModel):
    text: str
    source: str = "typed"


def status_sentence() -> str:
    st = runner.status()
    cur = st["current"]
    if not cur:
        return "Nothing running." + (f" {len(st['queue'])} queued." if st["queue"] else "")
    parts = [f"{cur['label']}"]
    if cur.get("step"):
        parts.append(f"now on {cur['step']}")
    if cur.get("runs"):
        parts.append(f"{cur['runs']} runs started")
    if cur.get("sanity"):
        parts.append(f"sanity {cur['sanity']}")
    return ", ".join(parts) + "."


def run_command(text: str, source: str) -> dict:
    """Used by the command box. Handles chains like
    "open the game and farm 1-7 three times, then collect rewards" - each part is
    queued in order and the replies are joined."""
    cmds = parse_many(text)
    results = [run_one(c, source) for c in cmds]
    if len(results) == 1:
        return results[0]
    done = [r for r in results if r["ok"]]
    said = [r["reply"].rstrip(".") for r in done]
    reply = (said[0] + "".join(f". Then {s[:1].lower()}{s[1:]}" for s in said[1:]) + ".") if said else ""
    missed = [c.text.strip() for c, r in zip(cmds, results) if not r["ok"]]
    if missed:
        reply += f" Didn't understand: {', '.join(repr(m) for m in missed)}."
    return {"ok": bool(done), "reply": reply.strip(), "kind": "chain",
            "steps": [{"kind": r["kind"], "reply": r["reply"], "ok": r["ok"]} for r in results]}


def run_one(c, source: str) -> dict:
    if c.kind == "unknown":
        return {"ok": False, "reply": c.reply, "kind": c.kind}
    if c.kind == "base":
        try:
            r = base_api.queue_shift(c.times - 1 if c.times else None, source)
        except ValueError as e:
            return {"ok": False, "reply": str(e), "kind": c.kind}
        return {"ok": True, "kind": c.kind, "reply": f"Changing the base to shift {r['label']}."}
    if c.kind == "stop":
        stop_jobs("stop command during a base shift")
        return {"ok": True, "reply": c.reply, "kind": c.kind}
    if c.kind == "status":
        return {"ok": True, "reply": status_sentence(), "kind": c.kind}
    if c.kind == "plan":
        r = queue_plan(None, source)
        if not r:
            return {"ok": False, "reply": "There's no saved plan. Make one in the Planner first.",
                    "kind": c.kind}
        return {"ok": True, "kind": c.kind,
                "reply": f"Checking your depot, then farming what {r['operator']} still needs."}
    stage = c.stage
    if c.kind == "farm" and c.event:
        evs = events.open_events()
        if not evs:
            return {"ok": False, "reply": "No supported event is open right now.", "kind": c.kind}
        stage = evs[0]["stages"][0]["code"]
        c.reply = c.reply.replace("the event stage", stage)
    potions = settings.potions_for_job() if c.kind in ("farm", "annihilation") else 0
    job = runner.submit(c.kind, stage, c.times, source=source, potions=potions)
    reply = c.reply + (f" Using up to {potions} sanity potion{'s' if potions > 1 else ''}."
                       if potions else "")
    return {"ok": True, "reply": reply, "kind": c.kind, "job": job.public()}


@app.post("/api/command")
def command(body: CommandBody):
    return run_command(body.text, body.source)


# ---------------------------------------------------------------------------- live updates
@app.websocket("/ws")
async def ws(socket_: WebSocket):
    _, _, ok = _client(socket_)
    if not ok:
        await socket_.close(code=4401)
        return
    await socket_.accept()
    loop = asyncio.get_running_loop()
    q: asyncio.Queue = asyncio.Queue(maxsize=500)

    def push(ev: dict):
        loop.call_soon_threadsafe(lambda: q.full() or q.put_nowait(ev))

    unsubscribe = runner.subscribe(push)
    try:
        while True:
            ev = await q.get()
            await socket_.send_text(json.dumps(ev))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        unsubscribe()


# ---------------------------------------------------------------------------- version / update
@app.get("/api/version")
def version():
    from server import updater
    return {"version": updater.current_version(), "build": updater.STARTED_STAMP}


@app.get("/api/changelog")
def changelog():
    """What changed in each version (CHANGELOG.json), newest first - for the "What's new" window."""
    try:
        return {"versions": json.loads((ROOT / "CHANGELOG.json").read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"versions": []}


@app.get("/api/update/check")
async def update_check():
    from server import updater
    return await asyncio.to_thread(updater.check)


class RepoBody(BaseModel):
    repo: str


@app.post("/api/update/repo")
def update_repo(body: RepoBody, request: Request):
    from server import updater
    _, local, _ = _client(request)
    if not local:
        raise HTTPException(403, "Do this from the PC.")
    try:
        updater.set_repo(body.repo)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"repo": updater.repo()}


class ChannelBody(BaseModel):
    channel: str          # stable | testing


@app.post("/api/update/channel")
async def update_channel(body: ChannelBody, request: Request):
    """Stable = main branch (default), Testing = dev branch. Returns a fresh check."""
    from server import updater
    _, local, _ = _client(request)
    if not local:
        raise HTTPException(403, "Do this from the PC.")
    try:
        updater.set_channel(body.channel)
    except ValueError as e:
        raise HTTPException(400, str(e))
    runner._say(f"Update channel: {'Testing (dev)' if body.channel == 'testing' else 'Stable'}.")
    return await asyncio.to_thread(updater.check)


@app.post("/api/update/apply")
async def update_apply(request: Request):
    from server import updater
    _, local, _ = _client(request)
    if not local:
        raise HTTPException(403, "Updates can only be installed from the PC.")
    if runner.status()["current"]:
        raise HTTPException(409, "Wait until the current job finishes (or press Stop).")
    try:
        return await asyncio.to_thread(updater.apply)
    except Exception as e:
        raise HTTPException(500, f"Update failed: {e}")


# ---- MAA itself: the app asks, a yes queues the update as a job
@app.get("/api/maa-update")
def maa_update_info():
    return {**core_update.info(), "updating": core_update.KIND in runner.active_kinds()}


def _pc_only(request: Request) -> None:
    if not _client(request)[1]:
        raise HTTPException(403, "Updates can only be installed from the PC.")


@app.post("/api/maa-update/check")
def maa_update_check():
    if not core_update.check(force=True):
        raise HTTPException(502, "Couldn't check for a new MAA version. Check your internet connection.")
    return maa_update_info()


@app.post("/api/maa-update/install")
def maa_update_install(request: Request):
    _pc_only(request)
    if core_update.KIND not in runner.active_kinds():
        runner.submit(core_update.KIND, label=f"Update MAA to {core_update.info()['latest'] or 'the newest version'}",
                      task_list=[])
    return maa_update_info()


@app.post("/api/maa-update/later")
def maa_update_later(request: Request):
    _pc_only(request)
    core_update.not_now()
    runner._emit({"type": "maa_update"})
    return maa_update_info()


@app.post("/api/shutdown")
def shutdown(request: Request):
    """Stop the background server (exit code 0, so start-server.ps1 doesn't restart it)."""
    from server import updater
    _, local, _ = _client(request)
    if not local:
        raise HTTPException(403, "Do this from the PC.")
    runner._say("Control panel stopped from Settings.")
    updater.restart_soon(0.8, 0)
    return {"ok": True}


# ---------------------------------------------------------------------------- official wallpapers
class WallpaperBody(BaseModel):
    id: int
    url: str
    title: str = ""
    author: str = ""


@app.get("/api/wallpapers")
def my_wallpapers():
    return {"wallpapers": wallpapers.local()}


@app.get("/api/wallpapers/fankit")
async def fankit_wallpapers(page: int = 1, size: int = 12):
    try:
        return await asyncio.to_thread(wallpapers.fankit, page, size)
    except Exception as e:
        raise HTTPException(502, f"Couldn't reach the Arknights site ({e}).")


@app.post("/api/wallpapers")
async def download_wallpaper(body: WallpaperBody):
    try:
        w = await asyncio.to_thread(wallpapers.download, body.id, body.url, body.title, body.author)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Download failed ({e}).")
    return {"wallpaper": w, "wallpapers": wallpapers.local()}


@app.delete("/api/wallpapers/{item_id}")
def delete_wallpaper(item_id: int):
    wallpapers.remove(item_id)
    return {"wallpapers": wallpapers.local()}


wallpapers.DIR.mkdir(parents=True, exist_ok=True)
app.mount("/mywallpapers", StaticFiles(directory=wallpapers.DIR), name="mywallpapers")


# ---------------------------------------------------------------------------- page
@app.get("/")
def index():
    return FileResponse(UI / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/", StaticFiles(directory=UI), name="static")


def _port_taken(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as c:
        c.settimeout(0.5)
        return c.connect_ex(("127.0.0.1", port)) == 0


def main():
    import sys
    import threading
    import uvicorn
    import webbrowser
    s = auth.server_settings()
    if _port_taken(s["port"]):
        # another panel already runs: exit 0, which also stops older restart loops (they stop on 0)
        print(f"A control panel already runs on port {s['port']}.")
        sys.exit(0)
    print(f"Control panel: http://localhost:{s['port']}  (PC)")
    for ip in _lan_ips():
        print(f"               http://{ip}:{s['port']}  (phone on the same Wi-Fi)")
    print("Keep this window open while you use the panel. Close it to stop.")
    if "--open" in sys.argv:
        threading.Timer(1.5, lambda: webbrowser.open(f"http://localhost:{s['port']}")).start()
    from server import updater
    updater.cleanup_old_exes()
    updater.ensure_packages(lambda text, level="INFO": runner._say(text, level))
    runner._say(f"Control panel started (port {s['port']}, version {updater.current_version()}).")
    autofarm.start_loop(queue_autofarm, runner._say)
    core_update.start_loop(runner._emit, runner._say)
    st = runner.status
    from addons.base.sleeper import SLEEPER
    # busy = a job runs/is queued, a finished job is still closing MuMu, or the sleep countdown runs
    updater.watch_for_updates(lambda: bool(st()["current"] or st()["queue"] or runner.finishing
                                           or SLEEPER.counting),
                              lambda text: runner._say(text))
    try:
        uvicorn.run(app, host=s["host"], port=s["port"], log_level="warning")
    finally:
        runner._say("Control panel stopped.")


if __name__ == "__main__":
    main()
