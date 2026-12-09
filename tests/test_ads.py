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
    def __init__(self, screens):
        self.screens, self.taps = list(screens), []

    def shot(self):
        return self.screens.pop(0)

    def tap(self, xy, wait=1.5):
        self.taps.append(xy)


def test_watcher_taps_x_and_warns_once():
    plain = Image.new("RGB", (1920, 1080), (30, 40, 60))
    dev = FakeDevice([plain, _screen_with_ad(), _screen_with_ad()])
    said = []
    w = ads.Watcher(dev, say=lambda t, lvl="INFO": said.append(lvl))
    assert [w.check_once() for _ in range(3)] == [False, True, True]
    assert dev.taps == [(1659, 139)] * 2 and said == ["WARN"]
