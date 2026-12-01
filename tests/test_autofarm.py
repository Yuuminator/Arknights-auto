"""Auto-farm: once a day at a set time, never a surprise run when you save the setting."""
from datetime import datetime

import pytest

from server import autofarm


def at(h, m=0, day=2):
    return datetime(2026, 12, day, h, m)


def test_off_by_default_and_needs_a_stage():
    s = autofarm.get()
    assert not s["enabled"] and not autofarm.is_due(s, at(23))
    with pytest.raises(ValueError):
        autofarm.update({"enabled": True}, now=at(8))


def test_runs_once_a_day_after_the_time():
    s = autofarm.update({"enabled": True, "stage": "1-7", "time": "18:00"}, now=at(8))
    assert not autofarm.is_due(s, at(17, 59))
    assert autofarm.is_due(s, at(18, 0))
    assert autofarm.is_due(s, at(22, 30))          # PC was off at 18:00: catches up later that day
    autofarm.mark_ran(at(18, 1))
    s = autofarm.get()
    assert not autofarm.is_due(s, at(23))
    assert autofarm.is_due(s, at(18, 0, day=3))     # tomorrow again


def test_turning_on_after_the_time_waits_for_tomorrow():
    s = autofarm.update({"enabled": True, "stage": "ce-6", "time": "07:00"}, now=at(12))
    assert s["stage"] == "CE-6"
    assert not autofarm.is_due(s, at(12, 1))
    assert autofarm.is_due(s, at(7, 0, day=3))


def test_changing_stage_only_keeps_todays_run():
    autofarm.update({"enabled": True, "stage": "1-7", "time": "18:00"}, now=at(8))
    s = autofarm.update({"stage": "CE-6"}, now=at(19))      # time passed, but only the stage changed
    assert autofarm.is_due(s, at(19))


def test_bad_time_is_refused():
    with pytest.raises(ValueError):
        autofarm.update({"time": "25:00"})


def test_next_run_and_wake():
    s = autofarm.update({"enabled": True, "stage": "1-7", "time": "18:00"}, now=at(8))
    assert autofarm.next_run(s, at(8)) == at(18).timestamp()
    autofarm.mark_ran(at(18, 5))
    assert autofarm.next_run(autofarm.get(), at(19)) == at(18, day=3).timestamp()
    assert autofarm.next_run(autofarm.update({"enabled": False})) is None


def test_queued_job_farms_until_out_then_store_and_rewards(monkeypatch):
    from server import app as app_mod
    seen = {}
    monkeypatch.setattr(app_mod.runner, "submit", lambda *a, **k: seen.update(k) or type(
        "J", (), {"public": lambda self: {}})())
    app_mod.queue_autofarm({"stage": "1-7", "mall": True, "award": True})
    types = [t["type"] for t in seen["task_list"]]
    assert types == ["StartUp", "Fight", "Mall", "Award"]
    fight = seen["task_list"][1]["params"]
    assert fight["stage"] == "1-7" and "times" not in fight and fight["stone"] == 0
    assert seen["source"] == "auto" and seen["label"].startswith("Auto-farm")
