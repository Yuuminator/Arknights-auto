"""Recruitment: MAA task settings and reading its output (no game)."""
import collections
import json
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


def _feed(r, job, *lines):
    for text in lines:
        r._parse(job, f"[2026-12-16 15:02:25 INFO ] {text}")


def _parsing_runner(tmp_path, monkeypatch):
    r = _runner(tmp_path, monkeypatch)
    r._changed = lambda: None
    r.said = []
    r._say = lambda text, level="INFO", source="ADD-ON": r.said.append((level, text))
    return r


FARM = [{"type": "StartUp"}, recruit(3, False), {"type": "Fight"}]


def test_auto_farm_recruitments_reach_the_report(tmp_path, monkeypatch):
    r = _parsing_runner(tmp_path, monkeypatch)
    job = rm.Job(2, "farm", "Auto-farm + recruitment ×3", FARM)
    _feed(r, job, "StartUp Start", "StartUp Completed", "Recruit Start",
          "RecruitResult: ★★★ Caster, Melee, Survival, Guard, Starter",
          "RecruitTagsSelected: Survival",
          "RecruitSpecialTag: Top Operator",
          "RecruitResult: ★★★★★★ Top Operator, Caster, AoE, Slow, Ranged",
          "Recruit Completed", "Fight Start")
    rep = json.loads((tmp_path / "recruit.json").read_text(encoding="utf-8"))
    assert [(s["level"], s["picked"], s["left"]) for s in rep["slots"]] == [
        (3, ["Survival"], False), (6, [], True)]
    assert len(rep["warnings"]) == 1
    assert [level for level, text in r.said if "Top Operator" in text] == ["WARN"]


def test_jobs_without_recruitment_leave_the_report_alone(tmp_path, monkeypatch):
    r = _parsing_runner(tmp_path, monkeypatch)
    _feed(r, rm.Job(1, "farm", "Farm", [{"type": "Fight"}]), "RecruitResult: ★★★ Guard, Melee")
    assert r.recruit_report()["slots"] == []
    # the daily runs config/maa/tasks/daily.toml: no task list here, but it may recruit
    _feed(r, rm.Job(2, "daily", "Daily", None), "RecruitResult: ★★★ Guard, Melee")
    assert len(r.recruit_report()["slots"]) == 1


def test_a_run_that_saw_no_slots_keeps_the_last_report(tmp_path, monkeypatch):
    r = _parsing_runner(tmp_path, monkeypatch)
    _feed(r, rm.Job(1, "farm", "Farm", FARM), "Recruit Start", "RecruitResult: ★★★★ Nuker, Slow")
    _feed(r, rm.Job(2, "farm", "Farm", FARM), "Recruit Start", "Recruit Completed")
    assert [s["level"] for s in r.recruit_report()["slots"]] == [4]


def test_same_job_id_after_a_restart_starts_a_new_report(tmp_path, monkeypatch):
    r = _parsing_runner(tmp_path, monkeypatch)
    _feed(r, rm.Job(1, "recruit", "Recruitment", FARM, created=1000.0), "RecruitResult: ★★★★ Nuker, Slow")
    r = _parsing_runner(tmp_path, monkeypatch)                  # panel restarted: reads the file
    assert [s["level"] for s in r.recruit_report()["slots"]] == [4]
    job = rm.Job(1, "farm", "Farm", FARM, created=2000.0)
    _feed(r, job, "RecruitResult: ★★★ Guard, Melee", "RecruitResult: ★★★ Sniper, AoE")
    assert [s["level"] for s in r.recruit_report()["slots"]] == [3, 3]


def test_older_report_files_are_still_read(tmp_path, monkeypatch):
    old = {"job": 1, "t": 5.0, "warnings": [],
           "slots": [{"level": 4, "tags": ["Nuker"], "picked": ["Nuker"], "left": False}]}
    r = _parsing_runner(tmp_path, monkeypatch)
    (tmp_path / "recruit.json").write_text(json.dumps(old), encoding="utf-8")
    assert r.recruit_report() == old
    _feed(r, rm.Job(1, "farm", "Farm", FARM), "RecruitResult: ★★★ Guard, Melee")
    assert [s["level"] for s in r.recruit_report()["slots"]] == [3]


def test_a_retry_does_whats_left_and_reports_its_own_slots(tmp_path, monkeypatch):
    r = _parsing_runner(tmp_path, monkeypatch)
    job = rm.Job(1, "recruit", "Recruitment ×3", [{"type": "StartUp"}, recruit(3, True)])
    _feed(r, job, "StartUp Start", "StartUp Completed", "Recruit Start",
          "RecruitResult: ★★★★ Nuker, Slow", "RecruitTagsSelected: Nuker")
    left = r.remaining_tasks(job)
    assert left[1]["params"]["times"] == 2
    _feed(r, rm.Job(2, "recruit", "Recruitment ×3 (retry)", left, is_retry=True),
          "StartUp Start", "StartUp Completed", "Recruit Start", "RecruitResult: ★★★ Guard, Melee")
    assert [s["level"] for s in r.recruit_report()["slots"]] == [3]
