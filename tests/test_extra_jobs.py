"""Farm card extras: daily/weekly rewards, credit store, Annihilation."""
import pytest

from server.commands import parse
from server.maa.tasks import build


def test_award_and_mall_are_separate_jobs():
    label, tasks = build("award")
    assert [t["type"] for t in tasks] == ["StartUp", "Award", "Award"] and tasks[1]["params"] == {"award": True, "mail": False}
    assert tasks[2]["params"] == {"award": False, "mail": True}
    label, tasks = build("mall")
    assert [t["type"] for t in tasks] == ["StartUp", "Mall"] and tasks[1]["params"]["shopping"] is True


def test_annihilation_never_uses_prime_and_runs_one_at_a_time():
    label, tasks = build("annihilation", times=3, potions=2)
    f = tasks[1]["params"]
    assert f["stage"] == "Annihilation" and f["times"] == 3 and f["series"] == 1
    assert f["stone"] == 0 and f["medicine"] == 2
    assert label == "Annihilation ×3"
    assert build("annihilation")[1][1]["params"]["times"] == 1


@pytest.mark.parametrize("text,n", [("jarvis run annihilation", 1), ("do annihilation 3 times", 3),
                                    ("hey jarvis annihilate twice", 1)])
def test_voice_annihilation(text, n):
    c = parse(text)
    assert c.kind == "annihilation" and c.times == n


def test_farm_with_ticked_extras_runs_in_order():
    from server.maa.tasks import farm_with_extras
    label, tasks = farm_with_extras("1-7", None, 0, ["award", "mall", "annihilation"], anni_times=2)
    assert [t["type"] for t in tasks] == ["StartUp", "Fight", "Fight", "Mall", "Award", "Award"]
    assert tasks[1]["params"]["stage"] == "Annihilation" and tasks[1]["params"]["times"] == 2
    assert tasks[2]["params"]["stage"] == "1-7"
    assert label == "Farm 1-7 + Annihilation ×2 + credit store + rewards"


def test_run_endpoint_accepts_extras(monkeypatch):
    from types import SimpleNamespace
    from fastapi.testclient import TestClient
    import server.app as appmod
    got = {}

    def fake_submit(kind, stage="", times=None, drops=None, source="panel", potions=0,
                    label=None, on_done=None, task_list=None, **kw):
        got.update(kind=kind, label=label, tasks=task_list)
        return SimpleNamespace(public=lambda: {"label": label})
    monkeypatch.setattr(appmod.runner, "submit", fake_submit)
    c = TestClient(appmod.app, client=("127.0.0.1", 1))
    c.post("/api/run", json={"kind": "farm", "stage": "1-7", "extras": ["award", "bogus"]})
    assert got["kind"] == "farm" and [t["type"] for t in got["tasks"]] == ["StartUp", "Fight", "Award", "Award"]


def test_annihilation_without_a_stage():
    from server.maa import tasks as tb
    label, tasks = tb.farm_with_extras(None, None, 0, ["annihilation"], anni_times=2)
    assert label == "Annihilation ×2"
    assert [t["type"] for t in tasks] == ["StartUp", "Fight"]
    assert tasks[1]["params"]["stage"] == "Annihilation" and tasks[1]["params"]["times"] == 2
    label, tasks = tb.farm_with_extras(None, None, 0, ["annihilation", "award"], anni_times=1)
    assert label == "Annihilation ×1 + rewards" and [t["type"] for t in tasks] == ["StartUp", "Fight", "Award", "Award"]
