"""[ADD-ON] Close ads drawn on top of the game.

Arknights has no ads, but some setups (a MuMu build with ads, a repackaged copy of the game,
a "booster" app) show a full-screen ad with a "Remove Ads" button and an X in the top right.
MAA can't see the game behind it, so the job gets stuck. While a job runs we look for that
button every few seconds and tap the X next to it.
"""
from __future__ import annotations

import threading
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError:
    Image = ImageChops = ImageStat = None

REF = Path(__file__).parent / "screens" / "remove_ads.png"
# 1920x1080: where the "Remove Ads" text (diamond + words, inside the button) normally sits
SPOT = (1480, 126)
SEARCH = 16                 # it may sit a few px off on other ads / screen sizes
STEP = 1                    # sharp white text: even 2 px off doubles the difference
X_FROM_SPOT = (179, 13)     # the X button, measured from the top-left of the text
LIMIT = 22                  # mean colour difference that counts as a match (game screens: 45+)
EVERY = 6                   # seconds between checks


def _ref() -> "Image.Image":
    global _REF
    try:
        return _REF
    except NameError:
        _REF = Image.open(REF).convert("RGB")
        return _REF


def find_close(im: "Image.Image") -> tuple[int, int] | None:
    """Where to tap to close the ad on this 1920x1080 screenshot, or None if there is no ad."""
    ref = _ref()
    w, h = ref.size
    best = None
    for dy in range(-SEARCH, SEARCH + 1, STEP):
        for dx in range(-SEARCH, SEARCH + 1, STEP):
            x, y = SPOT[0] + dx, SPOT[1] + dy
            diff = sum(ImageStat.Stat(ImageChops.difference(im.crop((x, y, x + w, y + h)), ref)).mean) / 3
            if best is None or diff < best[0]:
                best = (diff, x, y)
    if best and best[0] < LIMIT:
        xy = best[1] + X_FROM_SPOT[0], best[2] + X_FROM_SPOT[1]
        # Some ads only show the X after a countdown: until then, wait (tapping there could
        # open the ad instead of closing it)
        return xy if has_x(im, xy) else None
    return None


def _peak(g, x: int, y: int, fn) -> int:
    return fn(g.getpixel((x + i, y + j)) for i in (-1, 0, 1) for j in (-1, 0, 1))


def has_x(im: "Image.Image", xy: tuple[int, int]) -> bool:
    """A white X at xy: bright on both diagonals, dark straight up/down/left/right of the
    middle (a countdown number or an empty box fails this)."""
    g = im.convert("L")
    cx, cy = xy
    diag = [(cx + a, cy + b) for a in (-4, 4) for b in (-4, 4)] + [(cx, cy)]
    sides = [(cx, cy - 6), (cx, cy + 6), (cx - 6, cy), (cx + 6, cy)]
    return (all(_peak(g, x, y, max) > 130 for x, y in diag)
            and all(_peak(g, x, y, min) < 100 for x, y in sides))


# MuMu's own apps that draw the ads: its app store puts an ad for another game over whatever
# runs, a few seconds after the emulator starts. Taking away their "Display over other apps"
# permission hides it (the same fix botdaddy.app uses). The store itself stays installed: it
# also does sign-in and downloads.
AD_APPS = ("com.mumu.store", "com.mumu.launcher")
AD_PREFIXES = ("com.mumu.", "com.netease.mumu")


def ad_apps(installed: list[str]) -> list[str]:
    return [p for p in installed if p in AD_APPS or p.startswith(AD_PREFIXES)]


def block_overlays(device, say=print) -> list[str]:
    """Turn off 'Display over other apps' for MuMu's ad apps. Returns the apps changed now
    (empty when it was already off, or MuMu has none of them). Safe to run every job."""
    sh = lambda cmd: device._adb("shell", cmd).decode(errors="replace")
    listed = [l.split(":", 1)[1].strip() for l in sh("pm list packages").splitlines()
              if l.startswith("package:")]
    # MuMu hides its store from `pm list packages`, so ask for the known ones by name too
    known = [p for p in AD_APPS if p not in listed and "package:" in sh(f"pm path {p} 2>/dev/null; true")]
    changed = []
    for p in ad_apps(listed) + known:
        if "ignore" in sh(f"cmd appops get {p} SYSTEM_ALERT_WINDOW"):
            continue
        sh(f"cmd appops set {p} SYSTEM_ALERT_WINDOW ignore")
        changed.append(p)
    if changed:
        say("Turned off 'Display over other apps' for MuMu's " + ", ".join(changed)
            + " - that's what draws ads over the game.", "WARN")
    return changed


class Watcher:
    """Background check while a job runs. `device` needs shot() and tap() (formations.Device)."""

    def __init__(self, device, say=print):
        self.device, self.say = device, say
        self.closed = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def check_once(self) -> bool:
        xy = find_close(self.device.shot())
        if not xy:
            return False
        if not self.closed:
            # first ad seen: take the permission away again (hides it at once), then look again
            try:
                if block_overlays(self.device, self.say) and not find_close(self.device.shot()):
                    self.closed += 1
                    return True
            except Exception:
                pass
        self.device.tap(xy, wait=1.0)
        self.closed += 1
        if self.closed == 1:
            self.say("An ad was covering the game - closed it. Arknights has no ads, so it comes "
                     "from the emulator or from where the game was installed.", "WARN")
        return True

    def _loop(self) -> None:
        while not self._stop.wait(EVERY):
            try:
                self.check_once()
            except Exception:              # adb hiccup, emulator restarting: try again next time
                pass

    def start(self) -> "Watcher":
        if Image is not None and REF.exists():
            self._thread = threading.Thread(target=self._loop, daemon=True, name="ad-watcher")
            self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
