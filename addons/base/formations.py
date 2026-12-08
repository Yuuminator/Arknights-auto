"""[ADD-ON] Switch base rooms with the game's own saved formations (Overview -> Edit -> ⇄).

Much faster than MAA placing operators one by one: per room it is one tap.
Shift 1 of the plan = Formation 1, shift 2 = Formation 2, shift 3 = Formation 3.

How it works (screen positions are for 1920x1080 and scaled to the real screen size):
  base map -> Overview (Work Zones) -> Control Center "Edit" opens the formation dialog
  (Rooms 1/12). For each room, in the game's order: if the plan says this room changes,
  look at Formation N's ⇄ button: BLUE = different from now -> tap it; GREY = already in
  place -> leave it. Then › to the next room. Tap outside the dialog to close it.
Rooms the plan keeps the same as the shift before are not even looked at.
"""
from __future__ import annotations

import functools
import io
import subprocess
import time
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:          # Pillow missing: the Base page still works, only screen-reading steps fail
    Image = ImageChops = ImageStat = None

SCREENS = Path(__file__).parent / "screens"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Rooms in the formation dialog, in the game's order (› goes through them like this).
# Workshop and Training Room have no formations in the game; MAA does them.
GAME_ORDER = ["control", "meeting", "manufacture", "trading", "power", "hire"]
TAPPER_TYPES = {"control", "meeting", "manufacture", "trading", "power"}
MAX_FORMATIONS = 3

# 1920x1080 positions
P_OVERVIEW = (190, 180)          # base map: Overview button
P_WORK_TAB = (1420, 62)          # Overview: Work Zones tab
P_CC_EDIT = (760, 343)           # Overview: Control Center "Edit"
P_NEXT = (1715, 505)             # dialog: › next room
P_CLOSE = (150, 1000)            # outside the dialog
BTN_X = 1563                     # dialog: ⇄ buttons column
BTN_Y = {1: 625, 2: 850, 3: 877}  # formation 3 only after scrolling the dialog down
R_CC_TITLE = (380, 65, 1000, 140)
R_WORK_TAB = (1290, 25, 1560, 100)
R_OVERVIEW_BTN = (35, 130, 350, 233)
R_CONFIRM = (780, 895, 1140, 970)   # "Confirm the shift?" (a formation takes someone from another room)
P_CONFIRM = (1540, 1025)
P_CANCEL = (430, 1025)


def game_rooms(plan: dict) -> list[dict]:
    """The plan's rooms in the order the formation dialog shows them."""
    return [r for t in GAME_ORDER for r in plan["rooms"] if r["type"] == t]


def actions(plan: dict, shift: int) -> list[dict]:
    """Per room in the dialog: which formation to apply, or why it is skipped.
    A room with the same people as last shift is NOT skipped: the game's own button says
    whether it's already in place (grey) or not (blue), so a room that drifted (a failed
    run, a change by hand, someone taken by another room's formation) still gets fixed."""
    rooms = game_rooms(plan)
    seen: dict[str, int] = {}
    total = {l: sum(1 for r in rooms if r["label"] == l) for l in {r["label"] for r in rooms}}
    out = []
    for r in rooms:
        row = [c for c in plan["cells"][r["id"]][shift] if c]
        label = r["label"]
        if total[label] > 1:              # "FAC GOLD #2": tell same-named rooms apart in the log
            seen[label] = seen.get(label, 0) + 1
            label = f"{label} #{seen[label]}"
        a = {"room": r["id"], "type": r["type"], "label": label, "ops": row, "formation": None}
        if r["type"] not in TAPPER_TYPES:
            a["why"] = "done by MAA"
        elif r["skip"]:
            a["why"] = "room set to Skip"
        elif not row:
            a["why"] = "empty in this shift - left as it is"
        elif shift >= MAX_FORMATIONS:
            a["why"] = f"the game only keeps {MAX_FORMATIONS} formations"
        else:
            a["formation"] = shift + 1
        out.append(a)
    return out


# ------------------------------------------------------------------------------ device
class Device:
    def __init__(self, adb: str, address: str):
        self.adb, self.address = adb, address
        self.scale = 1.0

    def _adb(self, *args: str, timeout: float = 20) -> bytes:
        for attempt in range(3):
            r = subprocess.run([self.adb, "-s", self.address, *args], capture_output=True,
                               timeout=timeout, creationflags=NO_WINDOW)
            # (stdout of a screenshot is a big PNG: only look at short output)
            err = (r.stderr + (r.stdout if len(r.stdout) < 4096 else b"")).decode(errors="replace")
            # Android refuses taps for a moment while another window is in front (e.g. right
            # after the emulator or game starts): wait and try again
            if "INJECT_EVENTS" in err and attempt < 2:
                time.sleep(2)
                continue
            if r.returncode != 0 or "INJECT_EVENTS" in err:
                raise RuntimeError(f"ADB failed: {err.strip()[:200]}")
            return r.stdout
        return b""

    def shot(self) -> Image.Image:
        im = Image.open(io.BytesIO(self._adb("exec-out", "screencap", "-p"))).convert("RGB")
        self.scale = im.width / 1920
        return im.resize((1920, 1080)) if im.size != (1920, 1080) else im

    def tap(self, xy: tuple[int, int], wait: float = 1.5) -> None:
        x, y = (round(v * self.scale) for v in xy)
        self._adb("shell", "input", "tap", str(x), str(y))
        time.sleep(wait)

    def swipe(self, a: tuple[int, int], b: tuple[int, int], ms: int = 500, wait: float = 1.2) -> None:
        pts = [str(round(v * self.scale)) for v in (*a, *b)]
        self._adb("shell", "input", "swipe", *pts, str(ms))
        time.sleep(wait)


# ------------------------------------------------------------------------------ screen checks
@functools.lru_cache(maxsize=None)
def _ref(name: str) -> Image.Image:
    return Image.open(SCREENS / name).convert("RGB")


def looks_like(im: Image.Image, region: tuple, ref: str, limit: float = 22) -> bool:
    want = _ref(ref)
    got = im.crop(region)
    diff = ImageStat.Stat(ImageChops.difference(got, want)).mean
    return sum(diff) / 3 < limit


def in_dialog(im: Image.Image) -> bool:
    """The formation dialog: dark title bar over a light panel."""
    top, panel = im.getpixel((1000, 100)), im.getpixel((1000, 200))
    return max(top) < 70 and min(panel) > 170


def confirm_popup(im: Image.Image) -> bool:
    return looks_like(im, R_CONFIRM, "confirm_shift.png")


def button_state(im: Image.Image, y: int) -> str:
    """'blue' (would swap), 'grey' (already in place) or 'none' (no formation saved)."""
    states = []
    for yy in (y - 35, y + 35):
        r, g, b = im.getpixel((1545, yy))
        if r < 40 and 70 < g < 130 and 95 < b < 160:
            states.append("blue")
        elif abs(r - g) < 12 and abs(g - b) < 12 and 80 < r < 130:
            states.append("grey")
        else:
            states.append("none")
    return states[0] if states[0] == states[1] else "none"


# ------------------------------------------------------------------------------ the run
def open_dialog(dev: Device, say) -> None:
    """Base map -> Overview -> Work Zones -> Control Center Edit. Only taps screens it recognises."""
    for _ in range(4):
        im = dev.shot()
        if looks_like(im, R_CC_TITLE, "cc_title.png"):
            return
        if confirm_popup(im):
            dev.tap(P_CANCEL, 2)                             # left over from an earlier run
        elif in_dialog(im):
            dev.tap(P_CLOSE, 1.5)                            # dialog open on another room
        elif looks_like(im, R_WORK_TAB, "work_zones_tab.png"):
            dev.swipe((1200, 300), (1200, 950), 300)          # list back to the top
            dev.tap(P_CC_EDIT, 2)
        elif looks_like(im, R_WORK_TAB, "rest_zones_selected.png"):
            dev.tap(P_WORK_TAB, 1.5)                         # Overview, but on Rest Zones
        elif looks_like(im, R_OVERVIEW_BTN, "overview_button.png"):
            dev.tap(P_OVERVIEW, 2.5)                         # base map
        else:
            raise RuntimeError("not on the base screen - couldn't find the Overview")
    raise RuntimeError("couldn't open the formation screen (Overview -> Control Center -> Edit)")


def run(dev: Device, plan: dict, shift: int, say=print, stopped=lambda: False, dry: bool = False) -> dict:
    """dry=True: look only - report what would be tapped, swap nothing."""
    todo = actions(plan, shift)
    last = max((i for i, a in enumerate(todo) if a["formation"]), default=-1)
    result = {"swapped": [], "already": [], "missing": [], "not_switched": [], "skipped": [a["label"] for a in todo if not a["formation"]]}
    if last < 0:
        say("Formations: nothing changes this shift.")
        return result
    open_dialog(dev, say)
    try:
        _walk(dev, todo, last, result, say, stopped, dry)
    finally:
        tidy(dev)                       # never leave the dialog/popup open (MAA can't read it)
    return result


def tidy(dev: Device) -> bool:
    """Close a formation dialog or "Confirm the shift?" popup if one is showing."""
    did = False
    for _ in range(3):
        im = dev.shot()
        if confirm_popup(im):
            dev.tap(P_CANCEL, 2)
        elif in_dialog(im):
            dev.tap(P_CLOSE, 1.5)
        else:
            return did
        did = True
    return did


def _walk(dev, todo, last, result, say, stopped, dry) -> None:
    for i, a in enumerate(todo[:last + 1]):
        if stopped():
            raise RuntimeError("stopped")
        if i:
            dev.tap(P_NEXT, 1.6)
        n = a["formation"]
        if not n:
            if a["type"] in TAPPER_TYPES:
                say(f"Formations: {a['label']} skipped ({a['why']}).")
            continue
        if n == 3:
            dev.swipe((1000, 900), (1000, 300))
        y = BTN_Y[n]
        im = dev.shot()
        if not in_dialog(im):
            raise RuntimeError(f"the formation screen closed unexpectedly (at {a['label']})")
        state = button_state(im, y)
        if state == "blue" and dry:
            say(f"Formations (check): {a['label']} would switch to Formation {n}.")
            result["swapped"].append(a["label"])
        elif state == "blue":
            dev.tap((BTN_X, y), 1.5)
            im = dev.shot()
            if confirm_popup(im):
                # the formation takes operators from another room: the game asks first
                say(f"Formations: {a['label']} takes operators from another room - confirming.")
                dev.tap(P_CONFIRM, 2.5)
                im = dev.shot()
            if not in_dialog(im):
                raise RuntimeError(f"the formation screen closed unexpectedly (after {a['label']})")
            if button_state(im, y) != "grey" and n == 3:
                dev.swipe((1000, 900), (1000, 300))          # in case the list jumped back up
                im = dev.shot()
            if button_state(im, y) != "grey":
                say(f"Formations: {a['label']} - tapped Formation {n} but it didn't switch.", "WARN")
                result["not_switched"].append(a["label"])
                continue
            say(f"Formations: {a['label']} -> Formation {n}.")
            result["swapped"].append(a["label"])
        elif state == "grey":
            say(f"Formations: {a['label']} is already on Formation {n}.")
            result["already"].append(a["label"])
        else:
            say(f"Formations: {a['label']} has no Formation {n} saved in the game - left as it is.", "WARN")
            result["missing"].append(a["label"])


def tidy_step() -> dict:
    """[ADD-ON] Before MAA starts: close a formation dialog left open (e.g. by hand)."""
    def go(runner):
        st = runner.emulator
        if st and st.adb_address:
            try:
                if tidy(Device(st.adb_path or "adb", st.adb_address)):
                    runner._say("Closed a formation screen that was left open.")
            except Exception:
                pass                      # game not up yet etc. - MAA's StartUp handles it
    return {"name": "Tidy up", "type": "AddOn", "run": go}


def step(plan: dict, shift: int, dry: bool = False) -> dict:
    """The [ADD-ON] step for the job runner (runs between MAA's parts of a shift).
    dry=True: look only, swaps nothing."""
    def go(runner):
        st = runner.emulator
        if not st or not st.adb_address:
            raise RuntimeError("no emulator connection")
        dev = Device(st.adb_path or "adb", st.adb_address)
        say = lambda text, level="INFO": runner._say(text, level)
        res = run(dev, plan, shift, say, lambda: runner.stop_requested, dry=dry)
        if dry:
            say(f"Formations check (nothing swapped): {len(res['swapped'])} would switch, "
                f"{len(res['already'])} already in place, {len(res['skipped'])} skipped"
                + (f", {len(res['missing'])} with no formation saved" if res["missing"] else "") + ".")
            return
        say(f"Formations done: {len(res['swapped'])} swapped, {len(res['already'])} already in place, "
            f"{len(res['skipped'])} skipped" + (f", {len(res['missing'])} with no formation saved" if res["missing"] else "") + ".")
        if res["not_switched"]:
            # the shift fails, so the whole shift is redone (with a restarted emulator, then
            # after 15/30/60 min). Rooms already in place just show a grey button next time.
            raise RuntimeError("these rooms didn't switch: " + ", ".join(res["not_switched"]))
    return {"name": "Formations check" if dry else "Formations", "type": "AddOn", "run": go}
