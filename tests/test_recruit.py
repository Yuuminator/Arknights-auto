"""Recruitment: MAA task settings and reading its output (no game)."""
import collections
import threading

from server.maa import runner as rm
from server.maa.tasks import recruit, recruit_job


def test_recruit_settings_leave_top_operator_alone():
    p = recruit(4, True)["params"]
    assert p["select"] == [3, 4, 5] and p["confirm"] == [3, 4, 5]     # 6 missing -> slot left alone
    assert p["skip_robot"] is True and p["expedite"] is True and p["times"] == 4
    assert p["refresh"] is False
    label, tasks = recruit_job(2, False)
    assert label == "Recruitment ×2" and [t["type"] for t in tasks] == ["StartUp", "Recruit"]


def _runner(tmp_path, monkeypatch):
    monkeypatch.setattr(rm, "RECRUIT_FILE", tmp_path / "recruit.json")
    r = rm.Runner.__new__(rm.Runner)
    r._lock, r._subs, r.log = threading.Lock(), [], collections.deque()
    r._recruit = None
    del r._recruit
    return r


def test_reads_slots_and_warns_on_top_operator(tmp_path, monkeypatch):
    r = _runner(tmp_path, monkeypatch)
    said = []
    r._say = lambda text, level="INFO", source="ADD-ON": said.append((level, text))
    job = rm.Job(7, "recruit", "Recruitment", [])
    for line in ["[x INFO ] RecruitResult: ★★★★★ Senior Operator, Guard, DPS, Melee, Nuker",
                 "[x INFO ] RecruitTagsSelected: Senior Operator",
                 "[x INFO ] RecruitSpecialTag: Top Operator",
                 "[x INFO ] RecruitResult: ★★★★★★ Top Operator, Caster, AoE, Slow, Ranged"]:
        r._recruit_line(job, line)
    rep = r.recruit_report()
    assert [s["level"] for s in rep["slots"]] == [5, 6]
    assert rep["slots"][0]["picked"] == ["Senior Operator"] and not rep["slots"][0]["left"]
    assert rep["slots"][1]["left"] is True and "Top Operator" in rep["slots"][1]["tags"]
    assert rep["warnings"] and said[0][0] == "WARN"
    assert (tmp_path / "recruit.json").exists()


def test_big_batches_get_a_longer_stuck_limit():
    from server.maa import tasks
    assert tasks.recruit_timeout(20) == 45 * 60          # small batches keep the old limit
    assert tasks.recruit_timeout(200) == 210 * 60        # 10 min + 1 min per recruit
    assert tasks.recruit(200)["params"]["times"] == 200  # no hidden cap of 20
