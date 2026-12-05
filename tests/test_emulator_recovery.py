"""MuMu hangs or doesn't boot: force-close it and start again; a failed base shift is
retried after 15 / 30 / 60 min instead of a whole shift later."""
import subprocess

import pytest

from addons.emulator import mumu as mm
from addons.base import api as base_api
from addons.base import plan as bp


class FakeMuMu(mm.MuMu):
    """MuMu without MuMuManager.exe: `script` says what each launch does."""

    def __init__(self, boots, cfg=None):
        self.cfg = {"boot_timeout": 6, "boot_retries": 2, **(cfg or {})}
        self.index = "0"
        self.boots = list(boots)      # per launch: "ok", "hang" (never boots) or "frozen" (manager hangs)
        self.state = "off"
        self.calls = []

    def _run(self, *args, timeout=60):
        self.calls.append(args[0] if args[0] != "control" else args[3])
        if self.state == "frozen":
            raise mm.EmulatorError("MuMu isn't responding")
        if args[0] == "control" and args[3] == "launch":
            self.state = self.boots.pop(0) if self.boots else "hang"
            if self.state == "frozen":
                raise mm.EmulatorError("MuMu isn't responding")
            return {}
        if args[0] == "control" and args[3] == "shutdown":
            self.state = "off"
            return {}
        up = self.state == "ok"
        return {"is_process_started": self.state != "off", "is_android_started": up,
                "adb_host_ip": "127.0.0.1" if up else None, "adb_port": 16384 if up else None}

    def adb_path(self):
        return None

    def force_kill(self, log=print):
        self.calls.append("kill")
        self.state = "off"


@pytest.fixture(autouse=True)
def fast_clock(monkeypatch):
    t = [0.0]
    monkeypatch.setattr(mm.time, "sleep", lambda s: t.__setitem__(0, t[0] + s))
    monkeypatch.setattr(mm.time, "monotonic", lambda: t[0])


def test_boots_normally():
    m = FakeMuMu(["ok"])
    assert m.ensure_running(log=lambda s: None).adb_address == "127.0.0.1:16384"
    assert "kill" not in m.calls


def test_force_closes_and_restarts_when_it_doesnt_boot():
    m = FakeMuMu(["hang", "ok"])
    st = m.ensure_running(log=lambda s: None)
    assert st.android_started and m.calls.count("kill") == 1 and m.calls.count("launch") == 2


def test_recovers_when_mumumanager_itself_is_frozen():
    m = FakeMuMu([])
    m.state = "frozen"                       # MuMu stuck from before: every command hangs
    m.boots = ["ok"]
    st = m.ensure_running(log=lambda s: None)
    assert st.android_started and "kill" in m.calls


def test_gives_up_after_all_tries():
    m = FakeMuMu(["hang", "frozen", "hang"])
    with pytest.raises(mm.EmulatorError, match="3 tries"):
        m.ensure_running(log=lambda s: None)
    assert m.calls.count("kill") == 2


def test_shutdown_force_closes_a_frozen_mumu():
    m = FakeMuMu([])
    m.state = "frozen"
    m.shutdown(log=lambda s: None)
    assert m.calls[-1] == "kill"


def test_a_hung_mumumanager_is_an_emulator_error(monkeypatch):
    m = mm.MuMu.__new__(mm.MuMu)
    m.manager, m.index = "MuMuManager.exe", "0"

    def hang(*a, **k):
        raise subprocess.TimeoutExpired("MuMuManager.exe", 30)
    monkeypatch.setattr(mm.subprocess, "run", hang)
    with pytest.raises(mm.EmulatorError, match="isn't responding"):
        m.status()


def _plan(fails, t=1_000_000.0):
    return {"auto": True, "shift_hours": [12, 12, 12], "interval_hours": 12,
            "state": {"current": 2, "last_switch": t - 12 * 3600, "last_attempt": t, "fails": fails}}


def test_failed_shift_retries_soon_then_backs_off():
    t = 1_000_000.0
    assert base_api.is_due(_plan(0, t), t + 12 * 3600) and not base_api.is_due(_plan(0, t), t + 3600)
    assert not base_api.is_due(_plan(1, t), t + 14 * 60) and base_api.is_due(_plan(1, t), t + 15 * 60)
    assert base_api._next_due(_plan(2, t)) == t + 30 * 60
    assert base_api._next_due(_plan(3, t)) == t + 60 * 60
    assert base_api._next_due(_plan(9, t)) == t + 60 * 60


def test_success_clears_the_fail_count(monkeypatch):
    saved = {}
    p = _plan(3)
    monkeypatch.setattr(bp, "load", lambda: p)
    monkeypatch.setattr(bp, "save", lambda x: saved.update(x) or x)
    assert bp.mark_failed() == 4
    bp.mark_switched(0)
    assert saved["state"]["fails"] == 0
