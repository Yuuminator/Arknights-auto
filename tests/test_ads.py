"""Ads drawn over the game (a friend's MuMu showed full-screen ads with "Remove Ads" + X)."""
from PIL import Image, ImageDraw

from addons.emulator import ads


def _screen_with_ad(dx=0, dy=0, x_shown=True):
    im = Image.new("RGB", (1920, 1080), (30, 40, 60))
    im.paste(ads._ref(), (ads.SPOT[0] + dx, ads.SPOT[1] + dy))
    cx, cy = 1659 + dx, 139 + dy
    d = ImageDraw.Draw(im)
    if x_shown:
        d.line((cx - 6, cy - 6, cx + 6, cy + 6), fill="white", width=2)
        d.line((cx - 6, cy + 6, cx + 6, cy - 6), fill="white", width=2)
    else:                                            # countdown before the X appears
        d.text((cx - 3, cy - 6), "5", fill="white")
    return im


def test_finds_the_x_next_to_remove_ads():
    assert ads.find_close(_screen_with_ad()) == (1659, 139)
    assert ads.find_close(_screen_with_ad(-5, 3)) == (1654, 142)     # a bit off still works


def test_waits_while_the_ad_counts_down():
    # tapping there before the X shows could open the ad, so wait for a later check
    assert ads.find_close(_screen_with_ad(x_shown=False)) is None
    dev = FakeDevice([_screen_with_ad(x_shown=False), _screen_with_ad()])
    w = ads.Watcher(dev, say=lambda *a: None)
    assert [w.check_once(), w.check_once()] == [False, True] and dev.taps == [(1659, 139)]


def test_no_ad_no_tap():
    assert ads.find_close(Image.new("RGB", (1920, 1080), (30, 40, 60))) is None
    assert ads.find_close(Image.new("RGB", (1920, 1080), (255, 255, 255))) is None


class FakeDevice:
    def __init__(self, screens, packages=(), modes=None):
        self.screens, self.taps = list(screens), []
        self.packages, self.modes, self.cmds = packages, dict(modes or {}), []

    def _adb(self, *args):
        cmd = args[-1]
        self.cmds.append(cmd)
        if cmd == "pm list packages":       # like MuMu: its store is left out of the list
            return "".join(f"package:{p}\n" for p in self.packages if p != "com.mumu.store").encode()
        if cmd.startswith("pm path "):
            p = cmd.split()[2]
            return f"package:/data/app/{p}/base.apk".encode() if p in self.packages else b""
        parts = cmd.split()
        if parts[:3] == ["cmd", "appops", "get"]:
            return f"SYSTEM_ALERT_WINDOW: {self.modes.get(parts[3], 'allow')}".encode()
        if parts[:3] == ["cmd", "appops", "set"]:
            self.modes[parts[3]] = parts[5]
        return b""

    def shot(self):
        return self.screens.pop(0)

    def tap(self, xy, wait=1.5):
        self.taps.append(xy)


def test_mumu_store_loses_draw_over_apps_but_the_game_keeps_it():
    pkgs = ["com.YoStarEN.Arknights", "com.mumu.store", "com.mumu.launcher", "com.nemu.nlp",
            "com.android.chrome"]
    dev, said = FakeDevice([], pkgs), []
    assert sorted(ads.block_overlays(dev, say=lambda t, lvl="INFO": said.append(t))) == \
        ["com.mumu.launcher", "com.mumu.store"]
    assert dev.modes == {"com.mumu.store": "ignore", "com.mumu.launcher": "ignore"}
    assert len(said) == 1
    assert ads.block_overlays(dev, say=said.append) == [] and len(said) == 1   # already off: quiet


def test_no_mumu_apps_nothing_changes():
    dev = FakeDevice([], ["app.lawnchair", "com.YoStarEN.Arknights"])
    assert ads.block_overlays(dev) == [] and not any("set" in c for c in dev.cmds)


def test_ad_on_screen_is_hidden_by_the_permission_before_any_tap():
    plain = Image.new("RGB", (1920, 1080), (30, 40, 60))
    dev = FakeDevice([_screen_with_ad(), plain], ["com.mumu.store"])
    w = ads.Watcher(dev, say=lambda *a: None)
    assert w.check_once() and dev.taps == [] and dev.modes["com.mumu.store"] == "ignore"


def test_watcher_taps_x_and_warns_once():
    plain = Image.new("RGB", (1920, 1080), (30, 40, 60))
    dev = FakeDevice([plain, _screen_with_ad(), _screen_with_ad()])
    said = []
    w = ads.Watcher(dev, say=lambda t, lvl="INFO": said.append(lvl))
    assert [w.check_once() for _ in range(3)] == [False, True, True]
    assert dev.taps == [(1659, 139)] * 2 and said == ["WARN"]
