"""Base rotation grid -> MAA custom base plan. MAA is replaced by a recorder; nothing runs in game."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import server.app as appmod
from addons.base import api as base_api
from addons.base import plan as bp
from server.commands import parse


@pytest.fixture()
def tmp_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(bp, "FILE", tmp_path / "plan.json")
    monkeypatch.setattr(bp, "MAA_FILE", tmp_path / "my_rotation.json")
    return tmp_path


@pytest.fixture()
def client(tmp_plan, monkeypatch):
    queued = []

    def fake_submit(kind, stage="", times=None, drops=None, source="panel", potions=0,
                    label=None, on_done=None, task_list=None, **kw):
        queued.append({"kind": kind, "label": label, "source": source, "on_done": on_done, "tasks": task_list})
        return SimpleNamespace(public=lambda: {"label": label, "kind": kind})

    monkeypatch.setattr(appmod.runner, "submit", fake_submit)
    c = TestClient(appmod.app, client=("127.0.0.1", 1))
    c.queued = queued
    return c


def filled_plan():
    p = bp.default_plan()
    p["cells"]["cc"][0] = ["char_172_svrash", "char_102_texas", None, None, None]
    p["cells"]["dorm1"][0] = ["char_300_phenxi", None, None, None, None]
    p["cells"]["tp1"][1] = ["char_102_texas", None, None]
    p["fiammetta"][0] = {"target": "char_102_texas", "order": "post"}
    p["rest_ops"] = False          # dorms placed one by one (Rest Ops has its own test)
    return p


def test_default_matches_sheet_rooms():
    p = bp.default_plan()
    assert p["shifts"] == ["1", "2", "3", "4", "5", "6"]
    labels = [r["label"] for r in p["rooms"]]
    assert labels[:6] == ["CC", "RR", "WS", "HR", "TR", "DORM"]
    assert labels.count("FAC EXP") == 2 and labels.count("FAC GOLD") == 3 and labels.count("TP") == 2


def test_export_uses_chinese_names_and_skips_empty_rooms(tmp_plan):
    bp.save(filled_plan())
    doc = json.loads(bp.export_maa().read_text(encoding="utf-8"))
    assert len(doc["plans"]) == 12          # 6 shifts + 6 "restock only" entries
    s0 = doc["plans"][0]
    assert s0["rooms"]["control"] == [{"operators": ["银灰", "德克萨斯"], "sort": True, "autofill": False}]
    assert s0["rooms"]["dormitory"][0]["operators"] == ["菲亚梅塔"]
    # every room left empty this shift is skipped, so MAA never picks its own operators
    assert s0["rooms"]["trading"] == [{"skip": True}, {"skip": True}]
    assert s0["rooms"]["meeting"] == [{"skip": True}]
    assert all(r == {"skip": True} for r in s0["rooms"]["manufacture"])
    assert s0["Fiammetta"] == {"enable": True, "target": "德克萨斯", "order": "post"}
    assert doc["plans"][1]["Fiammetta"] == {"enable": False}
    # products follow the room
    s1 = doc["plans"][1]["rooms"]["trading"][0]
    assert s1["product"] == "LMD" and s1["operators"] == ["德克萨斯"]


def test_duplicate_operator_is_a_problem():
    p = filled_plan()
    p["cells"]["rr"][0] = ["char_172_svrash", None]
    assert any("SilverAsh" in x and "both" in x for x in bp.problems(bp.normalize(p)))


def test_rest_ops_skips_dorms_and_adds_the_tap(tmp_plan):
    p = filled_plan()
    p.pop("rest_ops")                                  # default: on
    p = bp.normalize(p)
    bp.save(p)
    doc = json.loads(bp.export_maa(p).read_text(encoding="utf-8"))
    assert doc["plans"][0]["rooms"]["dormitory"] == [{"skip": True}]
    assert doc["plans"][0]["Fiammetta"]["enable"] is True       # the swap still happens
    names = [t["name"] for t in bp.shift_tasks(p, 0)]
    assert names == ["Base shift 1", "Back to the base", "Rest Ops"]
    assert bp.shift_tasks(p, 0)[2]["params"]["task_names"] == ["AkRestOpsBegin"]
    p["rest_ops"] = False
    doc = json.loads(bp.export_maa(p).read_text(encoding="utf-8"))
    assert doc["plans"][0]["rooms"]["dormitory"][0]["operators"] == ["菲亚梅塔"]
    assert [t["name"] for t in bp.shift_tasks(p, 0)] == ["Base shift 1"]


def test_order_matches_how_maa_runs_a_shift():
    p = filled_plan()                                   # Fiammetta "post" on shift 0
    p["fiammetta"][0]["order"] = "pre"
    p["cells"]["fac1"][0] = ["char_102_texas", None, None]
    p["cells"]["cc"][0] = ["char_172_svrash", None, None, None, None]
    steps = bp.order_steps(p, 0)
    kinds = [(s["kind"], s.get("room")) for s in steps if s["kind"] != "skip"]
    # same order as the real MAA log: Fiammetta first, then CC ... factories, trading, power, dorm
    assert kinds == [("start", None), ("fiammetta", "dormitory"), ("fiammetta", "dormitory"),
                     ("room", "control"), ("room", "manufacture"), ("room", "dormitory")]
    assert steps[2]["ops"] == ["char_102_texas", "char_300_phenxi"]
    # "after": the swap moves to the end; Rest Ops adds a final tap and dorms become skips
    p["fiammetta"][0]["order"] = "post"
    p["rest_ops"] = True
    steps = bp.order_steps(p, 0)
    tail = [s["kind"] for s in steps if s["kind"] != "skip"][-3:]
    assert tail == ["fiammetta", "fiammetta", "restops"]
    assert any(s["kind"] == "skip" and s["title"] == "filled by Rest Ops" for s in steps)


def test_rest_ops_pipeline_file_is_valid():
    import pathlib
    root = pathlib.Path(bp.ROOT)
    tasks = json.loads((root / "config/maa/resource/tasks/tasks.json").read_text(encoding="utf-8"))
    for name, t in tasks.items():
        if "template" in t:
            assert (root / "config/maa/resource/template" / t["template"]).exists(), name
        for nxt in t.get("next", []):
            assert nxt in tasks or nxt == "Stop", (name, nxt)


def test_infrast_task_only_touches_used_facilities(tmp_plan):
    p = bp.normalize(filled_plan())
    p["rest_ops"] = False
    t = bp.infrast_task(p, 0)
    assert t["type"] == "Infrast" and t["params"]["mode"] == 10000 and t["params"]["plan_index"] == 0
    assert t["params"]["facility"] == ["Control", "Trade", "Dorm"]
    assert t["params"]["drones"] == "_NotUse"


def test_run_next_shift_then_mark_switched(client):
    client.put("/api/base/plan", json={"plan": filled_plan()})
    r = client.post("/api/base/run", json={}).json()
    assert r["shift"] == 0
    q = client.queued[0]
    assert [t["type"] for t in q["tasks"]] == ["StartUp", "Infrast"]
    base_api._runner = appmod.runner
    q["on_done"](SimpleNamespace(state="done"))
    assert bp.load()["state"]["current"] == 0
    assert client.post("/api/base/run", json={}).json()["shift"] == 1


def test_auto_rotate_does_not_retry_every_minute(client):
    client.put("/api/base/plan", json={"plan": filled_plan()})
    client.post("/api/base/run", json={})                      # attempt, never finishes
    p = bp.load()
    now = p["state"]["last_attempt"]
    assert not base_api.is_due(p, now + 60)                    # a minute later: not due
    assert base_api.is_due(p, now + 12 * 3600 + 1)             # next interval: due


def test_mark_done_starts_auto_from_next_shift(client):
    client.put("/api/base/plan", json={"plan": filled_plan()})
    base_api._runner = appmod.runner
    r = client.post("/api/base/mark", json={"shift": 0}).json()
    p = bp.load()
    assert p["state"]["current"] == 0 and p["auto"] is True
    assert "shift 2" in r["message"]
    assert not base_api.is_due(p, p["state"]["last_switch"] + 60)          # nothing right away
    assert base_api.is_due(p, p["state"]["last_switch"] + 12 * 3600 + 1)   # next one after 12 h
    assert bp.next_shift(p) == 1
    assert client.post("/api/base/mark", json={"shift": 9}).status_code == 400


def test_stopping_a_base_shift_turns_auto_rotate_off(client, monkeypatch):
    p = filled_plan()
    p["auto"] = True
    client.put("/api/base/plan", json={"plan": p})
    base_api._runner = appmod.runner
    monkeypatch.setattr(appmod.runner, "active_kinds", lambda: {"base"})
    client.post("/api/stop")
    assert bp.load()["auto"] is False


def test_stopping_other_jobs_keeps_auto_rotate_on(client, monkeypatch):
    # the real case: stopping a recruitment must not cancel tonight's base shifts
    p = filled_plan()
    p["auto"] = True
    client.put("/api/base/plan", json={"plan": p})
    base_api._runner = appmod.runner
    monkeypatch.setattr(appmod.runner, "active_kinds", lambda: {"recruit"})
    client.post("/api/stop")
    assert bp.load()["auto"] is True


def test_empty_plan_refuses_to_run(client):
    assert client.post("/api/base/run", json={}).status_code == 400


@pytest.mark.parametrize("text,n", [
    ("hey jarvis next shift", None), ("jarvis change shifts", None),
    ("rotate the base", None), ("swap the base to shift three", 3), ("base shift 2", 2),
])
def test_voice_base_commands(text, n):
    c = parse(text)
    assert c.kind == "base" and c.times == n


def test_voice_next_shift_queues(client):
    client.put("/api/base/plan", json={"plan": filled_plan()})
    r = client.post("/api/command", json={"text": "hey jarvis next shift", "source": "voice"}).json()
    assert r["ok"] and r["reply"] == "Changing the base to shift 1."
    assert client.queued[0]["source"] == "voice"


def test_each_shift_has_its_own_length():
    p = bp.normalize({**bp.default_plan(), "shifts": ["1", "2", "3"], "shift_hours": [17, 5]})
    assert p["shift_hours"] == [17, 5, 12]                      # missing -> the old fixed interval
    assert bp.shift_length(p, 0) == 17 and bp.shift_length(p, 1) == 5 and bp.shift_length(p, None) == 12
    t = 1_000_000.0
    p["auto"] = True
    p["state"] = {"current": 0, "last_switch": t, "last_attempt": t}
    assert not base_api.is_due(p, t + 16 * 3600) and base_api.is_due(p, t + 17 * 3600)
    assert base_api._next_due(p) == t + 17 * 3600
    p["state"] = {"current": 1, "last_switch": t, "last_attempt": t}
    assert base_api.is_due(p, t + 5 * 3600) and base_api._next_due(p) == t + 5 * 3600


def test_old_plans_keep_their_interval():
    p = bp.normalize({**bp.default_plan(), "interval_hours": 8})
    p.pop("shift_hours", None)
    assert bp.normalize(p)["shift_hours"] == [8] * len(p["shifts"])


def test_wake_up_only_for_things_that_want_it(monkeypatch):
    p = bp.normalize({**bp.default_plan(), "auto": True})
    p["state"] = {"current": 0, "last_switch": 1000.0, "last_attempt": 1000.0}
    monkeypatch.setattr(base_api, "wake_sources", [])
    assert base_api._next_wake(p) is None                       # base sleep off: no wake-up
    monkeypatch.setattr(base_api, "wake_sources", [lambda: 500.0])
    assert base_api._next_wake(p) == 500.0                      # auto-farm wants one
    p["sleep_between"] = True
    assert base_api._next_wake(p) == 500.0                      # the earlier of the two
    monkeypatch.setattr(base_api, "wake_sources", [lambda: None])
    assert base_api._next_wake(p) == 1000.0 + 12 * 3600


def test_pc_stays_awake_from_the_wake_up_until_the_run_starts(monkeypatch):
    # Windows wakes the PC 2 min early, then puts it back to sleep after ~2 min idle.
    # The app must hold it awake in that gap, or the 3 PM auto-farm is missed.
    p = bp.normalize({**bp.default_plan(), "auto": False})
    farm = 10_000.0
    monkeypatch.setattr(base_api, "wake_sources", [lambda: farm])
    assert base_api.run_due_soon(p, farm - 120)                 # just woke, run in 2 min
    assert base_api.run_due_soon(p, farm + 30)                  # due, not started yet
    assert not base_api.run_due_soon(p, farm - 3600)            # an hour away: may sleep
    assert not base_api.run_due_soon(p, farm + 3600)            # long overdue: don't stay up forever
    monkeypatch.setattr(base_api, "wake_sources", [lambda: None])
    assert not base_api.run_due_soon(p, farm)                   # nothing scheduled


def test_a_fresh_install_has_shift_lengths(tmp_plan):
    # no plan saved yet (new install): the Base tab still needs every field, e.g. "Shifts: 12 h / ..."
    p = bp.load()
    assert p["shift_hours"] == [p["interval_hours"]] * len(p["shifts"])
    assert p["shifts"][:3] == ["1", "2", "3"]
