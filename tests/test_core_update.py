"""New MAA versions: the app asks, only a yes installs, and a half-finished update is repaired."""
import json
import sys
import threading
import time

import pytest

from server.maa import core_update as cu
from server.maa import runner as rm


class FakeMaa:
    """versions: what `maa version` says, one per call (the last one repeats)."""

    def __init__(self, cache):
        self.versions, self.code, self.cache = ["6.23.1"], 0, cache
        self.online, self.lookups = "6.23.5", 0
        self.cmds, self.said = [], []

    def version(self):
        return self.versions.pop(0) if len(self.versions) > 1 else self.versions[0]

    def latest(self):
        self.lookups += 1
        if self.online is None:
            raise OSError("offline")
        return self.online

    def install(self, stopped=False, on_exec=lambda: None):
        def execute(cmd):
            self.cmds.append(cmd)
            on_exec()
            return self.code
        return cu.install(execute, lambda t, level="INFO": self.said.append((level, t)), lambda: stopped)


@pytest.fixture
def maa(monkeypatch, tmp_path):
    monkeypatch.setenv("MAA_CACHE_DIR", str(tmp_path))
    m = FakeMaa(tmp_path)
    monkeypatch.setattr(cu, "version", m.version)
    monkeypatch.setattr(cu, "_latest_online", m.latest)
    monkeypatch.setattr(cu, "_installed", None)
    return m


# ---------------------------------------------------------------- asking
def test_checks_every_12_hours_and_asks_when_theres_a_new_version(maa):
    now = time.time()
    assert cu.check(now=now) and cu.info(now) == {
        "current": "6.23.1", "latest": "6.23.5", "available": True, "ask": True}
    assert not cu.check(now=now + 3600) and maa.lookups == 1
    assert cu.check(now=now + cu.EVERY + 1) and maa.lookups == 2
    assert maa.cmds == []                                  # asking never installs anything


def test_not_now_asks_again_after_12_hours(maa):
    cu.check()
    cu.not_now()
    assert cu.info()["available"] and not cu.info()["ask"]
    assert cu.info(time.time() + cu.EVERY + 5)["ask"]


def test_newest_version_or_older_feed_doesnt_ask(maa):
    maa.versions = ["6.23.5"]
    cu.check()
    assert not cu.info()["ask"]
    maa.online = "6.23.4"
    cu.check(force=True)
    assert not cu.info()["available"]


def test_offline_keeps_what_it_knew_and_looks_again_soon(maa):
    cu.check()
    maa.online = None
    now = time.time()
    assert not cu.check(force=True, now=now) and cu.info()["latest"] == "6.23.5"
    maa.online = "6.23.6"
    assert cu.check(now=now + cu.RETRY + 1) and cu.info()["latest"] == "6.23.6"


def test_clock_set_back_doesnt_block_anything(maa):
    cu._save(latest="6.23.5", next_check=time.time() + 400 * 86400, ask_after=time.time() + 400 * 86400)
    assert cu.info()["ask"] and cu.check()


# ---------------------------------------------------------------- installing
def test_yes_installs_it_and_old_downloads_go(maa):
    for v in ("6.23.1", "6.23.5"):
        (maa.cache / f"MAA-v{v}-win-x64.zip").write_bytes(b"x")
    cu.check()
    maa.versions = ["6.23.1", "6.23.5"]
    assert maa.install() and maa.cmds == [cu.UPDATE] and "6.23.1 -> 6.23.5" in maa.said[-1][1]
    assert [p.name for p in maa.cache.glob("*.zip")] == ["MAA-v6.23.5-win-x64.zip"]
    assert not cu.info()["available"] and not cu.needs_repair()


def test_offline_install_changes_nothing(maa):
    maa.code = 1
    assert not maa.install() and maa.said[-1][0] == "WARN" and not cu.needs_repair()


def test_stopped_halfway_is_finished_by_the_next_job(maa):
    assert not maa.install(stopped=True) and cu.needs_repair()
    maa.versions = ["6.23.1", "6.23.5"]
    assert maa.install() and maa.cmds[-1] == cu.REINSTALL and not cu.needs_repair()


def test_failing_after_the_download_started_is_repaired_too(maa):
    maa.code = 1
    maa.install(on_exec=lambda: (maa.cache / "MAA-v6.23.5-win-x64.zip").write_bytes(b"x"))
    assert cu.needs_repair()


def test_dead_maa_fails_the_job_with_a_way_out(maa):
    maa.versions = [None]
    with pytest.raises(RuntimeError, match="Install.bat"):
        maa.install()
    assert maa.cmds == [cu.REINSTALL]


# ---------------------------------------------------------------- in the job queue
@pytest.fixture
def runner(maa, monkeypatch):
    r = rm.Runner.__new__(rm.Runner)
    r._lock, r._proc, r._stop_requested = threading.RLock(), None, False
    r._changed, r._emit = lambda: None, lambda e: None
    r._say = lambda t, level="INFO", source="ADD-ON": maa.said.append((level, t))
    r._other_maa_running = lambda: False
    r.order = []

    def emulator():
        r.order.append("emulator")
        raise rm.EmulatorError("stop here")
    monkeypatch.setattr(rm, "get_emulator", emulator)
    monkeypatch.setattr(r, "_run_update", lambda job, cmd: r.order.append(cmd) or maa.code, raising=False)
    return r


def job(kind):
    j = rm.Job(1, kind, kind, [])
    j.state, j.started = "running", time.time()
    return j


def test_update_job_doesnt_start_the_emulator(runner, maa):
    maa.versions = ["6.23.1", "6.23.5"]
    j = job(cu.KIND)
    runner._run_job(j)
    assert runner.order == [cu.UPDATE] and j.state == "done"


def test_failed_update_job_says_so(runner, maa):
    maa.code = 1
    j = job(cu.KIND)
    runner._run_job(j)
    assert j.state == "failed" and "old version" in j.message


def test_normal_jobs_never_update_by_themselves(runner, maa):
    cu.check()
    assert cu.info()["ask"]
    with pytest.raises(RuntimeError):
        runner._run_job(job("farm"))
    assert runner.order == ["emulator"]


def test_normal_job_repairs_an_unfinished_update_first(runner, maa):
    cu._save(installing=True)
    maa.versions = ["6.23.1", "6.23.5"]
    with pytest.raises(RuntimeError):
        runner._run_job(job("farm"))
    assert runner.order == [cu.REINSTALL, "emulator"] and not json.loads(cu.FILE.read_text())["installing"]


def test_hanging_update_is_given_up(monkeypatch):
    r = rm.Runner.__new__(rm.Runner)
    r._lock, r._proc = threading.RLock(), None
    monkeypatch.setattr(cu, "LIMIT", 1)
    t = time.time()
    assert r._run_update(job(cu.KIND), [sys.executable, "-c", "import time; time.sleep(60)"]) != 0
    assert time.time() - t < 20


# ---------------------------------------------------------------- the app's buttons
def test_api_update_queues_one_job_and_later_hides_the_question(maa, monkeypatch):
    from server import app as app_mod
    cu.check()
    queued, kinds = [], set()
    monkeypatch.setattr(app_mod.runner, "active_kinds", lambda: kinds)
    monkeypatch.setattr(app_mod.runner, "submit", lambda kind, **k: (queued.append(kind), kinds.add(kind)))
    monkeypatch.setattr(app_mod.runner, "_emit", lambda e: None)
    monkeypatch.setattr(app_mod, "_client", lambda req: ("127.0.0.1", True, True))
    assert app_mod.maa_update_info()["ask"]
    assert app_mod.maa_update_install(None)["updating"]
    app_mod.maa_update_install(None)                       # a second click doesn't queue it twice
    assert queued == [cu.KIND]
    kinds.clear()
    assert not app_mod.maa_update_later(None)["ask"]
    monkeypatch.setattr(app_mod, "_client", lambda req: ("192.168.1.5", False, True))
    with pytest.raises(app_mod.HTTPException):
        app_mod.maa_update_install(None)                   # only from the PC, like app updates
