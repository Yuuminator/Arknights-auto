"""Sanity: last MAA reading + 1 per 6 minutes, and stage costs."""
from server import sanity


def test_estimate_regens_one_per_six_minutes(tmp_path, monkeypatch):
    monkeypatch.setattr(sanity, "FILE", tmp_path / "sanity.json")
    assert sanity.estimate() == {"known": False}
    sanity.record(5, 210, now=1000.0)
    assert sanity.estimate(now=1000.0 + 359)["now"] == 5
    assert sanity.estimate(now=1000.0 + 360 * 10)["now"] == 15
    e = sanity.estimate(now=1000.0 + 360 * 999)
    assert e["now"] == 210 and e["full_at"] is None            # capped at the max


def test_over_max_stays_put(tmp_path, monkeypatch):
    monkeypatch.setattr(sanity, "FILE", tmp_path / "sanity.json")
    sanity.record(250, 210, now=0.0)                          # e.g. after a potion
    assert sanity.estimate(now=99999.0)["now"] == 250


def test_stage_costs(monkeypatch):
    fake = [{"stageId": "main_01-07", "code": "1-7", "apCost": 6, "existence": {"US": {"exist": True}}},
            {"stageId": "act50side_06", "code": "TD-6", "apCost": 21, "existence": {"US": {"exist": False}}},
            {"stageId": "main_01-07#f#", "code": "1-7", "apCost": 99, "existence": {"US": {"exist": True}}}]
    import addons.planner.data as data
    monkeypatch.setattr(data, "load", lambda name: fake)
    sanity._cost.cache_clear()
    assert sanity.stage_cost("1-7") == 6
    assert sanity.stage_cost("td-6") == 21                    # rerun Penguin hasn't marked for Global yet
    assert sanity.stage_cost("annihilation") == 25
    assert sanity.stage_cost("nope") is None
    sanity._cost.cache_clear()
