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
    app_mod.queue_autofarm({"stage": "1-7", "mall": True, "award": True, "recruit": False})
    types = [t["type"] for t in seen["task_list"]]
    assert types == ["StartUp", "Fight", "Mall", "Award", "Award"]
    fight = seen["task_list"][1]["params"]
    assert fight["stage"] == "1-7" and "times" not in fight and fight["stone"] == 0
    assert seen["source"] == "auto" and seen["label"].startswith("Auto-farm")


def test_wake_only_when_sleep_is_on():
    s = autofarm.update({"enabled": True, "stage": "1-7", "time": "18:00"}, now=at(8))
    assert autofarm.wake_at(s) is None
    s = autofarm.update({"sleep": True, "sleep_idle_minutes": 500})
    assert s["sleep_idle_minutes"] == 120 and autofarm.wake_at(s) == autofarm.next_run(s)


def test_after_the_run_it_sleeps_with_its_own_setting(monkeypatch):
    from server import app as app_mod
    seen, slept = {}, []
    monkeypatch.setattr(app_mod.runner, "submit", lambda *a, **k: seen.update(k) or type(
        "J", (), {"public": lambda self: {}})())
    monkeypatch.setattr(app_mod.base_api, "sleep_after", lambda on, mins: slept.append((on, mins)))
    app_mod.queue_autofarm({"stage": "1-7", "mall": False, "award": True, "sleep": True, "sleep_idle_minutes": 7})
    seen["on_done"](None)
    assert slept == [(True, 7)]


def test_daily_run_recruits_three_times_before_the_rewards(monkeypatch):
    from server import app as app_mod
    seen = {}
    monkeypatch.setattr(app_mod.runner, "submit", lambda *a, **k: seen.update(k) or type(
        "J", (), {"public": lambda self: {}})())
    s = autofarm.update({"stage": "1-7"})                      # recruitment is on by default
    assert s["recruit"] and s["recruit_times"] == 3 and not s["recruit_expedite"]
    app_mod.queue_autofarm(s)
    types = [t["type"] for t in seen["task_list"]]
    assert types == ["StartUp", "Recruit", "Fight", "Mall", "Award", "Award"]
    rec = seen["task_list"][1]["params"]
    assert rec["times"] == 3 and rec["expedite"] is False and 6 not in rec["select"]   # Top Operator left for you
    assert "recruitment ×3" in seen["label"]
    s = autofarm.update({"recruit_times": 99, "recruit_expedite": True})
    assert s["recruit_times"] == 10 and s["recruit_expedite"]


def test_auto_farm_uses_its_own_potion_count(monkeypatch):
    from server import app as app_mod
    seen = {}
    monkeypatch.setattr(app_mod.runner, "submit", lambda *a, **k: seen.update(k) or type(
        "J", (), {"public": lambda self: {}})())
    monkeypatch.setattr(app_mod.settings, "potions_for_job", lambda: 0)     # Farm card setting off
    s = autofarm.update({"stage": "CF-8", "potions_on": True, "potions": 3, "recruit": False})
    app_mod.queue_autofarm(s)
    fight = next(t for t in seen["task_list"] if t["type"] == "Fight")
    assert fight["params"]["medicine"] == 3 and fight["params"]["stone"] == 0 and "times" not in fight["params"]
    s = autofarm.update({"potions_on": False})
    app_mod.queue_autofarm(s)
    fight = next(t for t in seen["task_list"] if t["type"] == "Fight")
    assert fight["params"]["medicine"] == 0                                   # back to the Farm card setting
    assert autofarm.update({"potions": 500})["potions"] == 99


def test_annihilation_first_only_the_runs_missing_this_week(monkeypatch):
    from server import app as app_mod
    seen = {}
    monkeypatch.setattr(app_mod.runner, "submit", lambda *a, **k: seen.update(k) or type(
        "J", (), {"public": lambda self: {}})())
    left = {"n": 3}
    monkeypatch.setattr(app_mod.progress, "summary", lambda: {"annihilation": {"left": left["n"]}})
    s = autofarm.update({"stage": "1-7", "anni": True, "potions_on": True, "potions": 2})
    app_mod.queue_autofarm(s)
    tasks = seen["task_list"]
    assert [t["type"] for t in tasks] == ["StartUp", "Recruit", "Fight", "Fight", "Mall", "Award", "Award"]
    anni, farm = tasks[2]["params"], tasks[3]["params"]
    assert anni["stage"] == "Annihilation" and anni["times"] == 3 and anni["medicine"] == 0
    assert farm["stage"] == "1-7" and farm["medicine"] == 2              # potions only for the stage
    assert "Annihilation ×3" in seen["label"]
    left["n"] = 0                                                         # week done: no Annihilation
    app_mod.queue_autofarm(s)
    assert not any(t["params"].get("stage") == "Annihilation" for t in seen["task_list"] if t["type"] == "Fight")
    s = autofarm.update({"anni": False})
    left["n"] = 5
    app_mod.queue_autofarm(s)
    assert not any(t["params"].get("stage") == "Annihilation" for t in seen["task_list"] if t["type"] == "Fight")
