"""Stuck jobs: the watchdog stops MAA after the job's time limit, and a failed base shift
is retried once with a restarted emulator (but not after Stop)."""
import collections
import sys
import threading
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient

import server.app as appmod
from addons.base import api as base_api
from addons.base import plan as bp
from server.maa import runner as rm


def _runner(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "LOG_DIR", tmp_path)
    r = rm.Runner.__new__(rm.Runner)
    r._lock, r._subs, r.log = threading.Lock(), [], collections.deque()
    r._proc, r._stop_requested = None, False
    r._changed = lambda: None
    return r


def test_watchdog_stops_a_stuck_job(tmp_path, monkeypatch):
    r = _runner(tmp_path, monkeypatch)
    monkeypatch.setitem(rm.TIMEOUTS, "base", 1)
    said = []
    r._say = lambda text, level="INFO", source="ADD-ON": said.append((level, text))
    job = rm.Job(1, "base", "Base: shift 0", [])
    job.started = time.time()
    t0 = time.time()
    r._run_cmd(job, [sys.executable, "-c", "import time; time.sleep(60)"])
    assert time.time() - t0 < 20                      # killed, not waited out
    assert job.timed_out and any(lvl == "ERROR" and "stuck" in t for lvl, t in said)


def test_farm_jobs_get_a_long_limit():
    assert rm.TIMEOUTS["farm"] >= 3 * 3600 and rm.TIMEOUTS["base"] <= 30 * 60


def _plan_client(tmp_path, monkeypatch):
    monkeypatch.setattr(bp, "FILE", tmp_path / "plan.json")
    monkeypatch.setattr(bp, "MAA_FILE", tmp_path / "my_rotation.json")
    queued = []

    def fake_submit(kind, stage="", times=None, drops=None, source="panel", potions=0,
                    label=None, on_done=None, task_list=None, restart_emulator=False):
        queued.append({"label": label, "on_done": on_done, "restart": restart_emulator, "source": source})
        return SimpleNamespace(public=lambda: {"label": label})
    monkeypatch.setattr(appmod.runner, "submit", fake_submit)
    base_api._runner = appmod.runner
    p = bp.default_plan()
    p["cells"]["cc"][0] = ["char_172_svrash", None, None, None, None]
    p["rest_ops"] = False
    c = TestClient(appmod.app, client=("127.0.0.1", 1))
    c.put("/api/base/plan", json={"plan": p})
    return c, queued


def test_failed_shift_is_retried_once_with_a_fresh_emulator(tmp_path, monkeypatch):
    c, queued = _plan_client(tmp_path, monkeypatch)
    c.post("/api/base/run", json={"shift": 0})
    assert queued[0]["restart"] is False
    queued[0]["on_done"](SimpleNamespace(state="failed", message="Stuck", source="auto"))
    assert len(queued) == 2 and queued[1]["restart"] is True and "(retry)" in queued[1]["label"]
    queued[1]["on_done"](SimpleNamespace(state="failed", message="Stuck", source="auto"))
    assert len(queued) == 2                          # only one retry


def test_no_retry_after_stop(tmp_path, monkeypatch):
    c, queued = _plan_client(tmp_path, monkeypatch)
    c.post("/api/base/run", json={"shift": 0})
    queued[0]["on_done"](SimpleNamespace(state="stopped", message="", source="panel"))
    assert len(queued) == 1


def test_recent_jobs_survive_a_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "HISTORY_FILE", tmp_path / "jobs.json")
    r = _runner(tmp_path, monkeypatch)
    r.history, r._past = collections.deque(maxlen=rm.HISTORY_MAX), []
    job = rm.Job(1, "farm", "Farm 1-7", [])
    job.state = "done"
    r.history.appendleft(job)
    r._save_history()
    again = rm.Runner._load_history()                 # what a fresh server start reads
    assert again and again[0]["label"] == "Farm 1-7" and again[0]["state"] == "done"
