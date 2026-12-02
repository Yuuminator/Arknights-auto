"""Planner + potions end to end through the API, with MAA replaced by a recorder
(nothing runs in the game)."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import server.app as appmod
from addons.planner import api as planner_api
from addons.planner.plan import best_stage, make_plan, recipes, stages
from server import settings
from server.maa import tasks


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(planner_api, "SAVED", tmp_path / "plan.json")
    monkeypatch.setattr(settings, "FILE", tmp_path / "settings.json")
    queued = []

    def fake_submit(kind, stage="", times=None, drops=None, source="panel", potions=0,
                    label=None, on_done=None):
        q = {"kind": kind, "stage": stage, "times": times, "drops": drops, "source": source,
             "potions": potions, "on_done": on_done,
             # what MAA would actually be sent
             "tasks": tasks.build(kind, stage, times, drops, potions)[1]}
        queued.append(q)
        return SimpleNamespace(public=lambda: {"label": label or kind, "kind": kind, "stage": stage})

    monkeypatch.setattr(appmod.runner, "submit", fake_submit)
    c = TestClient(appmod.app, client=("127.0.0.1", 1))
    c.queued = queued
    return c


def finish_scan(q):
    """Pretend MAA's depot scan job finished successfully."""
    q["on_done"](SimpleNamespace(state="done", started=0, label="scan"))


def fights(queued):
    return [t for q in queued for t in (q["tasks"] or []) if t["type"] == "Fight"]


# ---------------------------------------------------------------- plan math
def test_orirock_cube_best_on_1_7():
    sid, rate, cost = best_stage("30012")
    assert stages()[sid]["code"] == "1-7" and cost < 6


def test_dualchip_made_in_factory():
    assert recipes()["3213"]["where"] == "Factory"
    assert "32001" in recipes()["3213"]["costs"]          # Chip Catalyst


def test_plan_uses_depot_first():
    from collections import Counter
    need = Counter({"30012": 10})
    assert make_plan(need, {"30012": 50})["stages"] == []
    p = make_plan(need, {"30012": 4})
    assert p["stages"][0]["stage"] == "1-7" and p["stages"][0]["drops"] == {"30012": 6}


# ---------------------------------------------------------------- farm all of it
TEXAS = {"id": "char_102_texas", "current": {"elite": 0, "level": 1},
         "target": {"elite": 2, "level": 1, "skill_level": 7}}


def test_farm_all_scans_first_then_farms_what_is_missing(client):
    p = client.post("/api/planner/plan", json=TEXAS).json()
    assert client.post("/api/planner/farm", json={}).status_code == 200
    # Step 1: only a scan is queued
    assert [q["kind"] for q in client.queued] == ["scan"]
    types = [t["type"] for t in client.queued[0]["tasks"]]
    assert types == ["StartUp", "Depot", "OperBox"]
    # Step 2: when the scan finishes, it re-plans and queues farming
    finish_scan(client.queued[0])
    farms = [q for q in client.queued if q["kind"] == "farm"]
    assert [f["stage"] for f in farms] == [s["stage"] for s in p["stages"]]


def test_failed_scan_farms_nothing(client):
    client.post("/api/planner/plan", json=TEXAS)
    client.post("/api/planner/farm", json={})
    client.queued[0]["on_done"](SimpleNamespace(state="stopped", started=0, label="scan"))
    assert [q["kind"] for q in client.queued] == ["scan"]


def test_replan_skips_what_you_now_have(client, monkeypatch):
    p = client.post("/api/planner/plan", json=TEXAS).json()
    # The fresh scan shows we now own plenty of everything
    monkeypatch.setattr(planner_api.inventory, "depot", lambda: {m["id"]: 9999 for m in p["materials"]}
                        | {"4001": 10**8, "2004": 9999})
    client.post("/api/planner/farm", json={})
    finish_scan(client.queued[0])
    assert [q["kind"] for q in client.queued] == ["scan"]          # nothing left to farm


def test_voice_farm_my_plan(client):
    client.post("/api/planner/plan", json=TEXAS)
    r = client.post("/api/command", json={"text": "hey jarvis farm my plan", "source": "voice"}).json()
    assert r["ok"] and "Checking your depot" in r["reply"]
    assert client.queued[0]["kind"] == "scan" and client.queued[0]["source"] == "voice"


def test_farm_without_plan(client):
    assert client.post("/api/planner/farm", json={}).status_code == 404


# ---------------------------------------------------------------- chained voice commands
def test_chain_queues_in_order(client):
    r = client.post("/api/command", json={
        "text": "hey jarvis open the game and farm 1-7 three times, then collect rewards",
        "source": "voice"}).json()
    assert r["ok"] and r["kind"] == "chain"
    assert [(q["kind"], q["stage"], q["times"]) for q in client.queued] == \
        [("farm", "1-7", 3), ("rewards", "", None)]
    assert all(q["source"] == "voice" for q in client.queued)
    assert r["reply"] == "Farming 1-7, 3 runs. Then collecting rewards, credit store and friends."


def test_chain_reports_what_it_missed(client):
    r = client.post("/api/command", json={"text": "farm 1-7 and then sing me a nice song"}).json()
    assert r["ok"] and [q["stage"] for q in client.queued] == ["1-7"]
    assert "Didn't understand" in r["reply"] and "sing me a nice song" in r["reply"]


# ---------------------------------------------------------------- operator pictures
def test_image_rejects_bad_names(client):
    for bad in ("..%2F..%2Fconfig%2Fserver", "char_../x", "foo", "char_A"):
        assert client.get(f"/api/planner/image/avatar/{bad}").status_code == 404
    assert client.get("/api/planner/image/banner/char_102_texas").status_code == 404


def test_image_served_from_cache(client, tmp_path, monkeypatch):
    monkeypatch.setattr(planner_api, "IMAGE_DIR", tmp_path / "images")
    p = tmp_path / "images" / "avatar" / "char_102_texas.png"
    p.parent.mkdir(parents=True)
    p.write_bytes(b"\x89PNG fake")
    r = client.get("/api/planner/image/avatar/char_102_texas")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"


# ---------------------------------------------------------------- potions, never rocks
def test_potions_off_by_default(client):
    client.post("/api/run", json={"kind": "farm", "stage": "1-7"})
    f = fights(client.queued)[0]["params"]
    assert f["medicine"] == 0 and f["stone"] == 0


def test_potions_on_applies_to_panel_voice_and_plan(client):
    r = client.post("/api/settings", json={"use_potions": True, "potion_max": 3}).json()
    assert (r["use_potions"], r["potion_max"]) == (True, 3)
    client.post("/api/run", json={"kind": "farm", "stage": "1-7"})
    client.post("/api/command", json={"text": "farm CE-6 twice", "source": "voice"})
    client.post("/api/planner/plan", json=TEXAS)
    client.post("/api/planner/farm", json={})
    finish_scan(next(q for q in client.queued if q["kind"] == "scan"))
    fs = fights(client.queued)
    assert len(fs) >= 3
    assert all(f["params"]["medicine"] == 3 for f in fs)
    assert all(f["params"]["stone"] == 0 for f in fs)


def test_rocks_can_never_be_turned_on(client):
    # Not a setting...
    s = client.post("/api/settings", json={"use_potions": True, "stone": 99}).json()
    assert "stone" not in s
    # ...and every kind of job MAA can get from us has stone = 0
    for kind in ("farm", "rewards", "startup", "close", "scan"):
        _, tl = tasks.build(kind, "1-7", 3, {"30012": 5}, potions=99)
        for t in tl or []:
            assert t.get("params", {}).get("stone", 0) == 0
