"""[ADD-ON] "Create formations": fill the game's base formations (presets) from the Base plan,
so "In-game formations" can switch shifts with one tap per room.

Per room (Control Center, Reception, factories, trading posts, power plants), in the game's
order: Overview -> Control Center "Edit" -> › to the room, then
  1. delete every formation the room has,
  2. for shift 1..3: tap "+ Preset Formation", tap the new formation's first slot (the game
     opens its operator picker), and let MAA pick the operators.

MAA does the picking with its own custom-plan code. It runs with a separate config
(tools/maa-formation) in which the steps that walk to a room are switched off, so MAA starts on
the picker we opened and always thinks it's filling the Control Center - whatever room it is.
It only ever touches the formation, never the room's current operators, drones or Fiammetta.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:          # Pillow missing: the Base page still works, only screen-reading steps fail
    Image = ImageChops = ImageStat = None

from . import plan as bp
from .formations import (MAX_FORMATIONS, NO_WINDOW, P_CLOSE, P_NEXT, SCREENS, TAPPER_TYPES, Device,
                         game_rooms, in_dialog, open_dialog, tidy)

ROOT = Path(__file__).resolve().parents[2]
CFG = ROOT / "tools" / "maa-formation"          # MAA config used only for this job
PLAN_FILE = CFG / "plan.json"
TASK_NAME = "_formation"

# 1920x1080 positions
TRASH_X = 448                    # dialog: red delete buttons column
P_DELETE_OK = (1264, 744)        # "Delete this preset formation?" -> ✓
SLOT_X = 768                     # first operator slot of a formation row
LAST_ROW_Y = 874                 # 3rd formation's slots, with the list scrolled to the bottom
ROW_ABOVE_ADD = 212              # a new formation's slots sit this far above "+ Preset Formation"
# operator picker (every room's, also 1-slot rooms that have no "Deselect All"):
P_PICKER_CONFIRM = (1770, 1000)  # blue Confirm button
P_PICKER_TITLE = (500, 170)      # grey room-name box, top left

# MAA steps replaced in the formation config: don't walk anywhere, the picker is already open
MAA_OVERRIDES = {
    "InfrastBegin": {"algorithm": "JustReturn", "next": ["Stop"]},
    # "find the room on the base map" finds the picker's grey room-name box instead (tapping it does nothing)
    "InfrastControl": {"template": "AkFormPicker.png", "roi": [280, 85, 110, 55], "templThreshold": 0.8},
    "InfrastControlMini": {"template": "AkFormPicker.png", "roi": [280, 85, 110, 55], "templThreshold": 0.8},
    "InfrastEnterFacility": {"algorithm": "JustReturn", "postDelay": 500},
    "InfrastEnterOperList": {"algorithm": "JustReturn", "action": "DoNothing", "postDelay": 200},
}


# ------------------------------------------------------------------------------ what to make
def rooms_to_make(plan: dict) -> list[dict]:
    """Rooms that switch by formation, with the operators of each formation (shift 1..3).
    A room is left out if it's set to Skip or has nobody in any shift."""
    n = min(len(plan["shifts"]), MAX_FORMATIONS)
    out = []
    for i, r in enumerate(game_rooms(plan)):
        if r["type"] not in TAPPER_TYPES or r["skip"]:
            continue
        shifts = [[c for c in plan["cells"][r["id"]][s] if c] for s in range(n)]
        if any(shifts):
            out.append({"room": r, "index": i, "shifts": shifts})
    return out


def room_sig(item: dict) -> str:
    """What a room's formations were made from; changes when its operators change."""
    return json.dumps(item["shifts"])


def missing(plan: dict) -> list[dict]:
    """Rooms whose formations weren't made from the plan as it is now."""
    made = plan.get("formations_made") or {}
    return [x for x in rooms_to_make(plan) if made.get(x["room"]["id"]) != room_sig(x)]


# ------------------------------------------------------------------------------ screen helpers
def _find_add_button(im: Image.Image) -> int | None:
    """y of "+ Preset Formation" in the dialog, or None (room already has 3 formations)."""
    want = Image.open(SCREENS / "preset_add.png").convert("RGB")
    best, best_y = 99.0, None
    for y in range(420, 1080 - want.height, 6):
        got = im.crop((900, y, 900 + want.width, y + want.height))
        d = sum(ImageStat.Stat(ImageChops.difference(got, want)).mean) / 3
        if d < best:
            best, best_y = d, y
    return best_y + want.height // 2 if best < 25 else None


def _trash_buttons(im: Image.Image) -> list[int]:
    """y of each red delete button showing in the dialog."""
    ys, run = [], []
    for y in range(480, 1060, 3):
        r, g, b = im.getpixel((TRASH_X, y))
        if r > 130 and r - g > 45 and r - b > 45:
            run.append(y)
        elif run:
            if len(run) >= 4:
                ys.append(run[len(run) // 2])
            run = []
    return ys


def _delete_popup(im: Image.Image) -> bool:
    r, g, b = im.getpixel((1500, 744))
    return r > 90 and g < 40 and b < 40 and min(im.getpixel((960, 480))) > 220


def _on_picker(im: Image.Image) -> bool:
    r, g, b = im.getpixel(P_PICKER_CONFIRM)
    t = im.getpixel(P_PICKER_TITLE)
    return r < 40 and 90 < g < 145 and 140 < b < 200 and all(185 < v < 225 for v in t)


def _wait_for(dev: Device, check, timeout: float = 15, every: float = 0.7):
    """Screenshots until check(image) is true (slow PCs/emulators need longer than a fixed wait).
    Returns the image that matched, or None after `timeout` seconds."""
    end = time.time() + timeout
    while True:
        im = dev.shot()
        if check(im):
            return im
        if time.time() >= end:
            return None
        time.sleep(every)


def _fail(dev: Device, why: str) -> RuntimeError:
    """Save what the screen showed (logs/formation-error.png) and make the error."""
    try:
        p = ROOT / "logs" / "formation-error.png"
        p.parent.mkdir(exist_ok=True)
        dev.shot().save(p)
        why += f" (screenshot: logs/{p.name})"
    except Exception:
        pass
    return RuntimeError(why)


def _scroll_down(dev: Device) -> None:
    for _ in range(2):
        dev.swipe((1000, 950), (1000, 450), 400, 0.8)


def _scroll_up(dev: Device) -> None:
    for _ in range(2):
        dev.swipe((1000, 560), (1000, 1040), 400, 0.8)


# ------------------------------------------------------------------------------ MAA
def prepare_maa_config(profile: Path) -> None:
    """tools/maa-formation: our profile + the overrides above + the picker template."""
    (CFG / "profiles").mkdir(parents=True, exist_ok=True)
    (CFG / "tasks").mkdir(parents=True, exist_ok=True)
    (CFG / "resource" / "tasks").mkdir(parents=True, exist_ok=True)
    (CFG / "resource" / "template").mkdir(parents=True, exist_ok=True)
    shutil.copy(profile, CFG / "profiles" / "default.toml")
    shutil.copy(SCREENS / "picker_title_720.png", CFG / "resource" / "template" / "AkFormPicker.png")
    (CFG / "resource" / "tasks" / "tasks.json").write_text(json.dumps(MAA_OVERRIDES, indent=2), encoding="utf-8")
    (CFG / "tasks" / f"{TASK_NAME}.json").write_text(json.dumps({"tasks": [{
        "name": "Pick operators", "type": "Infrast", "params": {
            "mode": 10000, "filename": str(PLAN_FILE), "plan_index": 0, "facility": ["Control"],
            "drones": "_NotUse", "threshold": 0.3, "replenish": False,
            "dorm_notstationed_enabled": False, "dorm_trust_enabled": False}}]}, indent=2), encoding="utf-8")


def write_pick(ops: list[str]) -> list[str]:
    """The one-room plan MAA gets: "Control Center" with these operators (MAA's Chinese names)."""
    names = [n for n in (bp.zh_name(c) for c in ops) if n]
    PLAN_FILE.write_text(json.dumps({"title": "Create formations", "plans": [{
        "name": "formation", "rooms": {"control": [{"operators": names, "sort": True, "autofill": False}]}}]},
        ensure_ascii=False), encoding="utf-8")
    return names


def run_maa(runner, say) -> bool:
    env = {**os.environ, "MAA_CONFIG_DIR": str(CFG)}
    proc = subprocess.Popen(["maa", "run", TASK_NAME, "--batch"], env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                            creationflags=NO_WINDOW)
    runner._proc = proc                      # so Stop kills it
    for line in proc.stdout:
        line = line.strip()
        if "CustomInfrastRoomOperators" in line or " ERROR" in line:
            say("MAA: " + line.split("] ", 1)[-1], "WARN" if "ERROR" in line else "INFO")
    return proc.wait() == 0


# ------------------------------------------------------------------------------ the run
def make_room(dev: Device, item: dict, runner, say) -> list[str]:
    """Delete the room's formations, then make formation 1..n. Returns problems (empty = fine).
    The dialog must be open on this room."""
    label, problems = item["room"]["label"], []
    bp.mark_room_made(item["room"]["id"], None)          # not done until all its formations are made
    _scroll_up(dev)
    for _ in range(6):                                   # 1. delete every formation
        im = dev.shot()
        ys = _trash_buttons(im)
        if not ys:
            break
        dev.tap((TRASH_X, ys[0]), 0.5)
        if not _wait_for(dev, _delete_popup, 8):
            raise _fail(dev, f"{label}: the delete question didn't show up")
        dev.tap(P_DELETE_OK, 0.5)
        _wait_for(dev, lambda im: in_dialog(im) and not _delete_popup(im), 8)
    else:
        raise RuntimeError(f"{label}: couldn't delete the old formations")
    say(f"Formations: {label} - old formations deleted.")

    for s, ops in enumerate(item["shifts"]):              # 2. formation s+1
        if runner.stop_requested:
            raise RuntimeError("stopped")
        _scroll_down(dev)
        add = _find_add_button(dev.shot())
        if add is None:
            raise RuntimeError(f"{label}: no '+ Preset Formation' button for formation {s + 1}")
        dev.tap((996, add), 2.5)
        if not ops:
            say(f"Formations: {label} formation {s + 1} - nobody in this shift, left empty.")
            continue
        _scroll_down(dev)
        add = _find_add_button(dev.shot())
        slot_y = (add - ROW_ABOVE_ADD) if add else LAST_ROW_Y
        dev.tap((SLOT_X, slot_y), 1)
        if not _wait_for(dev, _on_picker, 15):
            raise _fail(dev, f"{label}: the operator picker didn't open for formation {s + 1}")
        if runner.stop_requested:
            dev.tap((68, 58), 2)                           # leave the picker without saving
            raise RuntimeError("stopped")
        names = write_pick(ops)
        say(f"Formations: {label} formation {s + 1} - MAA picks {len(names)} operator(s).")
        if not run_maa(runner, say):
            problems.append(f"formation {s + 1}: MAA didn't finish")
        im = _wait_for(dev, lambda i: in_dialog(i) or _on_picker(i), 15) or dev.shot()
        if _on_picker(im) and not in_dialog(im):          # MAA couldn't confirm: leave without saving
            dev.tap((68, 58), 2)
            problems.append(f"formation {s + 1}: not saved")
        elif not in_dialog(im):
            raise _fail(dev, f"{label}: the formation screen closed unexpectedly")
    return problems


def run(dev: Device, plan: dict, runner, say) -> dict:
    todo = rooms_to_make(plan)
    if not todo:
        raise RuntimeError("Nothing to make: put operators in the rooms on the Base tab first.")
    prepare_maa_config(ROOT / "config" / "maa" / "profiles" / "default.toml")
    result = {"done": [], "problems": {}}
    open_dialog(dev, say)
    at = 0
    try:
        for item in todo:
            for _ in range(item["index"] - at):
                dev.tap(P_NEXT, 1.6)
            at = item["index"]
            probs = make_room(dev, item, runner, say)
            if not probs:
                bp.mark_room_made(item["room"]["id"], room_sig(item))
            if probs:
                result["problems"][item["room"]["label"]] = probs
                say(f"Formations: {item['room']['label']} - " + "; ".join(probs), "WARN")
            else:
                result["done"].append(item["room"]["label"])
                say(f"Formations: {item['room']['label']} done.")
    finally:
        if _on_picker(dev.shot()):
            dev.tap((68, 58), 2)              # leave a picker without saving
        tidy(dev)
    return result


def step(plan: dict, only: set[str] | None = None) -> dict:
    """The [ADD-ON] job step. only = room ids to do (None = every formation room)."""
    def go(runner):
        st = runner.emulator
        if not st or not st.adb_address:
            raise RuntimeError("no emulator connection")
        dev = Device(st.adb_path or "adb", st.adb_address)
        say = lambda text, level="INFO": runner._say(text, level)
        p = plan
        if only:
            p = {**plan, "rooms": [r if r["id"] in only else {**r, "skip": True} for r in plan["rooms"]]}
        res = run(dev, p, runner, say)
        runner._emit({"type": "base"})
        say(f"Create formations: {len(res['done'])} room(s) done"
            + (f", problems in {', '.join(res['problems'])}" if res["problems"] else "") + ".",
            "WARN" if res["problems"] else "INFO")
        if res["problems"]:
            raise RuntimeError("some formations weren't made - see the log")
    return {"name": "Create formations", "type": "AddOn", "run": go}
