"""In-game formations: which rooms get tapped, the shift's task list, and the tapper
against a pretend screen (no emulator)."""
from types import SimpleNamespace

from PIL import Image

from addons.base import formations as fm
from addons.base import plan as bp

BLUE, GREY = (0, 99, 125), (105, 105, 105)


def plan3():
    p = bp.default_plan()
    p["shifts"] = ["0", "12", "24"]
    p = bp.normalize(p)
    p["cells"]["cc"] = [["char_172_svrash"] + [None] * 4] * 2 + [["char_102_texas"] + [None] * 4]
    p["cells"]["rr"] = [["char_101_sora", None], ["char_102_texas", None], ["char_103_angel", None]]
    p["cells"]["hr"] = [["char_300_phenxi"]] * 3
    p["cells"]["fac1"][1] = ["char_105_fang", None, None]
    p["formations"] = True
    return bp.normalize(p)


def test_actions_map_shift_to_formation_and_check_unchanged_rooms_too():
    p = plan3()
    p["state"]["current"] = 0
    acts = {a["room"]: a for a in fm.actions(p, 1)}
    assert [a["type"] for a in fm.actions(p, 1)][:2] == ["control", "meeting"]   # dialog order
    assert acts["cc"]["formation"] == 2      # same people as shift 1: still checked in the game
    assert acts["rr"]["formation"] == 2
    assert acts["fac1"]["formation"] == 2
    assert acts["fac2"]["formation"] is None and "empty" in acts["fac2"]["why"]
    assert acts["hr"]["why"] == "done by MAA"


def test_same_named_rooms_get_numbers():
    p = plan3()
    for r in p["rooms"]:
        if r["type"] == "manufacture":
            r["label"] = "FAC GOLD"
    labels = [a["label"] for a in fm.actions(p, 1) if a["type"] == "manufacture"]
    assert labels[:2] == ["FAC GOLD #1", "FAC GOLD #2"] and len(set(labels)) == len(labels)


def test_shift_tasks_with_formations():
    p = plan3()
    tasks = bp.shift_tasks(p, 1)
    assert [t["name"] for t in tasks] == ["Base shift 2", "Back to the base", "Formations", "Rest Ops"]
    assert tasks[2]["type"] == "AddOn" and callable(tasks[2]["run"])
    # MAA only does rooms without formations (here the Office) - never CC/RR/factories
    assert tasks[0]["params"]["facility"] == ["Office"]
    p["formations"] = False
    assert "Control" in bp.shift_tasks(p, 1)[0]["params"]["facility"]


def test_order_card_with_formations():
    p = plan3()
    p["state"]["current"] = 0
    steps = bp.order_steps(p, 1)
    kinds = [s["kind"] for s in steps]
    assert kinds.index("room") < kinds.index("formations") < kinds.index("formation") < kinds.index("restops")
    assert any(s["kind"] == "formation" and s["label"] == "RR" and "Formation 2" in s["title"] for s in steps)


def test_more_than_three_shifts_is_a_problem():
    p = plan3()
    p["shifts"] = ["0", "12", "24", "36"]
    assert any("only 3" in x for x in bp.problems(bp.normalize(p)))


# ------------------------------------------------------------------------------ pretend screen
class FakeDevice:
    """Formation dialog: room index + which formation each room is on."""
    def __init__(self, current: list[int], saved: int = 3, asks: set[int] = frozenset()):
        self.current, self.saved, self.asks = current, saved, asks   # asks: rooms that pop "Confirm the shift?"
        self.room, self.scrolled, self.open, self.taps = None, False, False, []
        self.popup = None
        self.confirm = Image.open(fm.SCREENS / "confirm_shift.png")
        self.title = Image.open(fm.SCREENS / "cc_title.png")
        self.tab = Image.open(fm.SCREENS / "work_zones_tab.png")

    def shot(self):
        im = Image.new("RGB", (1920, 1080), (200, 200, 200))
        if self.popup is not None:
            im = Image.new("RGB", (1920, 1080), (49, 49, 49))
            im.paste(self.confirm, fm.R_CONFIRM[:2])
            return im
        if not self.open:
            im.paste(self.tab, fm.R_WORK_TAB[:2])
            return im
        im.paste((45, 45, 45), (366, 50, 1626, 157))      # dialog title bar
        im.paste((209, 209, 209), (366, 157, 1626, 240))  # light panel
        if self.room == 0:
            im.paste(self.title, fm.R_CC_TITLE[:2])
        shown = [2, 3] if self.scrolled else [1, 2]
        for n in shown:
            y = fm.BTN_Y[3] if (self.scrolled and n == 3) else (655 if self.scrolled else fm.BTN_Y[n])
            if n > self.saved:
                continue
            colour = GREY if self.current[self.room] == n else BLUE
            for yy in range(y - 60, y + 60):
                im.putpixel((1545, yy), colour)
        return im

    def tap(self, xy, wait=0):
        self.taps.append(xy)
        if self.popup is not None:
            if xy == fm.P_CONFIRM:
                self.current[self.room] = self.popup
            self.popup = None
            return
        if xy == fm.P_CC_EDIT:
            self.open, self.room, self.scrolled = True, 0, False
        elif xy == fm.P_NEXT:
            self.room, self.scrolled = (self.room + 1) % len(self.current), False
        elif xy == fm.P_CLOSE:
            self.open = False
        elif xy[0] == fm.BTN_X:
            n = 3 if self.scrolled else (1 if xy[1] == fm.BTN_Y[1] else 2)
            if self.room in self.asks:
                self.popup = n
            else:
                self.current[self.room] = n

    def swipe(self, a, b, ms=500, wait=0):
        if self.open:
            self.scrolled = True


def test_tapper_taps_only_blue_and_skips_unchanged():
    p = plan3()
    p["state"]["current"] = 1
    rooms = fm.game_rooms(p)
    dev = FakeDevice([2] * len(rooms))
    dev.current[1] = 3                              # RR is already on formation 3
    logs = []
    res = fm.run(dev, p, 2, say=lambda t, lvl="INFO": logs.append(t))
    assert res["swapped"] == ["CC"]                 # CC: formation 3, tapped after scrolling
    assert res["already"] == ["RR"]                 # grey: left alone
    assert dev.current[0] == 3 and not dev.open     # dialog closed at the end
    btn_taps = [t for t in dev.taps if t[0] == fm.BTN_X]
    assert btn_taps == [(fm.BTN_X, fm.BTN_Y[3])]


def test_dry_run_swaps_nothing():
    p = plan3()
    dev = FakeDevice([1] * len(fm.game_rooms(p)))
    res = fm.run(dev, p, 1, say=lambda *a: None, dry=True)
    assert "RR" in res["swapped"] and all(t[0] != fm.BTN_X for t in dev.taps)
    assert dev.current[1] == 1


def test_missing_formation_is_reported_not_tapped():
    p = plan3()
    dev = FakeDevice([1] * len(fm.game_rooms(p)), saved=1)
    res = fm.run(dev, p, 1, say=lambda *a: None)
    assert "RR" in res["missing"] and all(t[0] != fm.BTN_X for t in dev.taps)


def test_room_that_doesnt_switch_fails_the_shift_so_it_is_redone(monkeypatch):
    import pytest
    p = plan3()
    dev = FakeDevice([1] * len(fm.game_rooms(p)))
    real_tap = dev.tap

    def stuck_tap(xy, wait=0):              # RR's button does nothing
        if xy[0] == fm.BTN_X and dev.room == 1:
            dev.taps.append(xy)
            return
        real_tap(xy, wait)
    dev.tap = stuck_tap
    monkeypatch.setattr(fm, "Device", lambda adb, addr: dev)
    runner = SimpleNamespace(emulator=SimpleNamespace(adb_address="x", adb_path="adb"),
                             stop_requested=False, _say=lambda *a: None)
    with pytest.raises(RuntimeError, match="didn't switch: RR"):
        fm.step(p, 1)["run"](runner)
    assert dev.current[0] == 2              # the rooms that did switch stay switched


def test_runner_runs_maa_and_addon_steps_in_order(monkeypatch):
    from server.maa import runner as rm
    r = rm.Runner.__new__(rm.Runner)
    r._stop_requested, r._lock, r._proc, r.emulator = False, __import__("threading").Lock(), None, None
    r._subs, r.log = [], __import__("collections").deque()
    r._changed = lambda: None
    calls = []
    monkeypatch.setattr(rm, "get_emulator", lambda: SimpleNamespace(ensure_running=lambda log: "emu"))
    monkeypatch.setattr(rm, "write_maa_profile", lambda st: None)
    monkeypatch.setattr(r, "_other_maa_running", lambda: False, raising=False)
    monkeypatch.setattr(rm, "TASK_DIR", __import__("pathlib").Path(__import__("tempfile").mkdtemp()))

    def fake_cmd(job, cmd, parse=False, quiet_fail=False):
        if cmd[1] == "run":
            import json
            calls.append(("maa", [t["name"] for t in json.loads((rm.TASK_DIR / "_panel.json").read_text())["tasks"]]))
        return 0
    monkeypatch.setattr(r, "_run_cmd", fake_cmd, raising=False)
    job = rm.Job(1, "base", "x", [{"name": "A", "type": "StartUp"}, {"name": "B", "type": "Custom"},
                                  {"name": "T", "type": "AddOn", "run": lambda run: calls.append(("addon", run.emulator))},
                                  {"name": "C", "type": "Custom"}])
    job.state = "running"
    r._run_job(job)
    # the game opens on its own first (sanity is read from the main menu there), then the rest
    assert calls == [("maa", ["A"]), ("maa", ["B"]), ("addon", "emu"), ("maa", ["C"])]
    assert job.state == "done"


def test_confirm_popup_is_confirmed():
    p = plan3()
    p["state"]["current"] = 0
    dev = FakeDevice([1] * len(fm.game_rooms(p)), asks={1})       # RR takes someone from another room
    logs = []
    res = fm.run(dev, p, 1, say=lambda t, lvl="INFO": logs.append(t))
    assert "RR" in res["swapped"] and dev.current[1] == 2
    assert fm.P_CONFIRM in dev.taps and any("confirming" in x for x in logs)


def test_stops_if_the_screen_is_unexpected():
    p = plan3()
    dev = FakeDevice([1] * len(fm.game_rooms(p)))
    real_tap = dev.tap

    def tap(xy, wait=0):
        real_tap(xy, wait)
        if xy == fm.P_NEXT:
            dev.open = False            # something closed the dialog
    dev.tap = tap
    import pytest
    with pytest.raises(RuntimeError, match="closed unexpectedly"):
        fm.run(dev, p, 1, say=lambda *a: None)


# ------------------------------------------------------------------------------ drones + shard restock
def test_drones_go_to_the_picked_factory_and_shards_restock(tmp_path, monkeypatch):
    import json
    monkeypatch.setattr(bp, "MAA_FILE", tmp_path / "my_rotation.json")
    p = plan3()
    p["rooms"] = [dict(r, product="Originium Shard") if r["id"] == "fac3" else r for r in p["rooms"]]
    p["drones_room"] = "fac3"
    p["cells"]["fac3"][1] = ["char_102_texas", None, None]
    p = bp.normalize(p)
    doc = json.loads(bp.export_maa(p).read_text(encoding="utf-8"))
    assert doc["plans"][0]["drones"] == {"enable": True, "room": "manufacture", "index": 3, "rule": "all", "order": "pre"}
    # with formations MAA only walks through the factories: every factory is "skip" (operators kept)
    assert all(r == {"skip": True} for r in doc["plans"][1]["rooms"]["manufacture"])
    # restock is its own first pass (its own plan entry: all skip, no Fiammetta, no drones)
    names = [t["name"] for t in bp.shift_tasks(p, 1)]
    assert names[:2] == ["Restock Shard factories", "Base shift 2"]
    r = bp.shift_tasks(p, 1)[0]["params"]
    assert r["replenish"] is True and r["facility"] == ["Mfg"] and r["plan_index"] == 4
    extra = doc["plans"][4]
    assert extra["Fiammetta"] == {"enable": False} and extra["drones"] == {"enable": False}
    # the Shard factory is NOT skipped there (MAA only reads the product - and restocks - in rooms
    # it doesn't skip); it gets this shift's operators. Everything else is skipped.
    fac3 = extra["rooms"]["manufacture"][2]
    assert fac3["product"] == "Originium Shard" and fac3["autofill"] is False
    assert sum(x != {"skip": True} for rooms in extra["rooms"].values() for x in rooms) == 1
    # the restock list ends at the last Shard factory: MAA doesn't open the factories after it
    assert extra["rooms"]["manufacture"][-1] is not None and len(extra["rooms"]["manufacture"]) == 3
    main = bp.infrast_task(p, 1)["params"]
    assert main["replenish"] is False and "Mfg" in main["facility"]          # Mfg for the drones
    kinds = [s["kind"] for s in bp.order_steps(p, 1)]
    assert kinds.index("restock") < kinds.index("drones") < kinds.index("formations")
    # Fiammetta "before": MAA does the drones in a quick visit before her swap - still after the restock
    p["fiammetta"][1] = {"target": "char_102_texas", "order": "pre"}
    kinds = [s["kind"] for s in bp.order_steps(p, 1)]
    assert kinds.index("restock") < kinds.index("drones") < kinds.index("fiammetta") < kinds.index("formations")
    # ...and then MaaCore does that drones visit by itself, so the shift pass doesn't walk every
    # factory again afterwards (it only tapped through skipped rooms)
    assert "Mfg" not in bp.infrast_task(p, 1)["params"]["facility"]


def test_no_drones_no_shards_means_no_factory_visit():
    p = plan3()
    t = bp.infrast_task(p, 1)
    assert "Mfg" not in t["params"]["facility"] and bp.restock_task(p, 1) is None
    p["drones_room"] = "not-a-room"
    assert bp.normalize(p)["drones_room"] is None


def test_drones_on_a_trading_post():
    p = plan3()
    p["drones_room"] = "tp2"
    p = bp.normalize(p)
    assert bp.drones(p)["type"] == "trading" and bp.drones(p)["index"] == 2
    assert "Trade" in bp.infrast_task(p, 0)["params"]["facility"]
