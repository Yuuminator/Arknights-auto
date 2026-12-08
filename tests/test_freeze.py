"""Frozen emulator: MAA's own errors stop the job right away, and any job (not only base
shifts) is retried once with a restarted emulator, redoing only what's left."""
import collections
import threading

from server.maa import runner as rm
from server.maa import tasks as tb


def _runner():
    r = rm.Runner.__new__(rm.Runner)
    r._lock, r._subs, r.log = threading.RLock(), [], collections.deque()
    r._proc, r._stop_requested = None, False
    r.queue = collections.deque()
    r._ids = iter(range(100, 200))
    r._wake = threading.Event()
    r._changed = lambda: None
    r.said = []
    r._say = lambda text, level="INFO", source="ADD-ON": r.said.append((level, text))
    r._emit = lambda e: None
    return r


def feed(r, job, *lines):
    for i, text in enumerate(lines):
        lvl = "ERROR" if ("Error" in text or "Failed" in text) else ("WARN" if "Reconnect " in text or "Disconnected" in text else "INFO")
        r._parse(job, f"[2026-11-28 18:50:{i:02d} {lvl:<5}] {text}")


def test_reconnects_then_screencap_failures_stop_the_job_at_once():
    # last night's log, 18:50-18:51
    r = _runner()
    job = rm.Job(1, "farm", "Farm 1-7", [])
    feed(r, job, "StartUp Start", "StartUp Completed", "Fight Start",
         "Reconnect 0 times", "Reconnect 1 times")
    assert not job.frozen                         # one or two reconnects can still recover
    feed(r, job, "Reconnect 2 times")
    assert "connection" in job.frozen


def test_a_reconnect_that_works_is_fine():
    r = _runner()
    job = rm.Job(1, "farm", "Farm 1-7", [])
    feed(r, job, "Reconnect 0 times", "ReconnectSuccess", "Reconnect 0 times", "ReconnectSuccess",
         "Reconnect 0 times")
    assert not job.frozen


def test_game_not_opening_counts_as_frozen():
    r = _runner()
    job = rm.Job(1, "recruit", "Recruitment", [])
    feed(r, job, "StartUp Start", "StartUp Error")
    assert "didn't open" in job.frozen


def test_retry_only_redoes_whats_left():
    _, tasks = tb.farm_with_extras("1-7", 10, 0, ["annihilation", "mall", "award"], anni_times=3)
    job = rm.Job(1, "farm", "Farm", tasks)
    r = _runner()
    # StartUp done, annihilation done, farming 4 of 10 done when it froze
    feed(r, job, "StartUp Start", "StartUp Completed", "Fight Start", "Mission started (3 times, use 0 sanity)",
         "Fight Completed", "Fight Start", "Mission started (4 times, use 24 sanity)")
    left = r.remaining_tasks(job)
    fights = [t for t in left if t["type"] == "Fight"]
    assert len(fights) == 1 and fights[0]["params"]["times"] == 6     # 10 - 4
    assert left[0]["type"] == "StartUp"                               # game opens again
    assert any(t["type"] == "Mall" for t in left) and any(t["type"] == "Award" for t in left)
    assert tasks[2]["params"]["times"] == 10                          # original untouched


def test_recruit_retry_counts_recruits_already_made():
    _, tasks = tb.recruit_job(20, True)
    job = rm.Job(1, "recruit", "Recruitment ×20", tasks)
    r = _runner()
    feed(r, job, "StartUp Start", "StartUp Completed", "Recruit Start",
         *["RecruitTagsSelected: Guard"] * 7)
    left = r.remaining_tasks(job)
    assert [t["type"] for t in left] == ["StartUp", "Recruit"] and left[1]["params"]["times"] == 13


def test_retry_counts_only_maa_tasks_not_our_own_steps():
    # "Create formations": [tidy (add-on), StartUp, Back to base, make formations (add-on)]
    tidy, make = {"name": "Tidy up", "type": "AddOn"}, {"name": "Make", "type": "AddOn"}
    back = {"name": "Back to the base", "type": "Custom", "params": {"task_names": ["InfrastBegin"]}}
    job = rm.Job(1, "formations", "Create formations", [tidy, tb.start_up(), back, make])
    r = _runner()
    feed(r, job, "StartUp Start", "StartUp Completed", "Custom Start", "Custom Completed")
    left = r.remaining_tasks(job)
    assert [t["name"] for t in left] == ["Tidy up", "Start game", "Make"]   # back-to-base was done
    assert r._current_task(job) is back


def test_frozen_job_is_retried_once_with_a_restarted_emulator():
    r = _runner()
    subs = []
    r.submit = lambda kind, **kw: subs.append((kind, kw))
    _, tasks = tb.recruit_job(4, True)
    job = rm.Job(1, "recruit", "Recruitment ×4", tasks)
    job.state, job.frozen = "failed", "the game didn't open"
    assert r._retry_if_frozen(job)
    kind, kw = subs[0]
    assert kind == "recruit" and kw["restart_emulator"] and kw["front"] and kw["is_retry"]
    retry = rm.Job(2, "recruit", kw["label"], kw["task_list"], is_retry=True)
    retry.state, retry.frozen = "failed", "again"
    assert not r._retry_if_frozen(retry)                              # only once


def test_no_retry_after_stop_for_normal_failures_or_for_base():
    r = _runner()
    r.submit = lambda kind, **kw: (_ for _ in ()).throw(AssertionError("no retry expected"))
    job = rm.Job(1, "farm", "Farm", [])
    job.state = "failed"                                              # e.g. stage not unlocked
    assert not r._retry_if_frozen(job)
    job.frozen = "x"
    r._stop_requested = True                                          # you pressed Stop
    assert not r._retry_if_frozen(job)
    r._stop_requested = False
    base = rm.Job(2, "base", "Base: shift 0", [])
    base.state, base.frozen = "failed", "x"                           # base has its own retry
    assert not r._retry_if_frozen(base)


def test_only_the_mail_failing_still_counts_as_done():
    # his auto-farm on 2026-12-02: rewards claimed, then MAA couldn't find the mail button
    _, tasks = tb.farm_with_extras("CF-8", None, 0, ["mall", "award"])
    r = _runner()
    job = rm.Job(1, "farm", "Auto-farm", tasks)
    feed(r, job, "StartUp Start", "StartUp Completed", "Fight Start", "Fight Completed",
         "Mall Start", "Mall Completed", "Award Start", "Award Completed", "Award Start", "Award Error")
    assert job.warnings == ["couldn't collect the mail"] and not job.message
    assert r._only_optional_failed(job)


def test_rewards_failing_is_still_a_failure():
    _, tasks = tb.farm_with_extras("CF-8", None, 0, ["award"])
    r = _runner()
    job = rm.Job(1, "farm", "Auto-farm", tasks)
    feed(r, job, "StartUp Start", "StartUp Completed", "Fight Start", "Fight Completed",
         "Award Start", "Award Error")
    assert job.message == "Award failed" and not r._only_optional_failed(job)
