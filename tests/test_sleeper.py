"""Sleep between shifts: never sleeps while the PC is in use. All Windows calls are faked."""
import time

import pytest

from addons.base import sleeper as sl


@pytest.fixture()
def fake(monkeypatch):
    calls = {"sleep": 0, "scheduled": [], "cleared": 0}
    monkeypatch.setattr(sl, "sleep_now", lambda: calls.__setitem__("sleep", calls["sleep"] + 1))
    monkeypatch.setattr(sl, "schedule_wake", lambda when: calls["scheduled"].append(when) or True)
    monkeypatch.setattr(sl, "clear_wake", lambda: calls.__setitem__("cleared", calls["cleared"] + 1))
    monkeypatch.setattr(sl, "COUNTDOWN", 1)
    monkeypatch.setattr(sl.time, "sleep", lambda s: None)
    return calls


PLAN = {"sleep_between": True, "sleep_idle_minutes": 10}


def run(s, plan, idle, busy=False):
    said, events = [], []
    s._countdown(plan, lambda: busy, lambda t, lvl="INFO": said.append(t), events.append)
    return said, events


def test_wake_task_follows_the_next_shift(fake):
    s = sl.Sleeper()
    due = time.time() + 3600
    s.ensure(due, True)
    assert fake["scheduled"] and abs(fake["scheduled"][0] - (due - sl.WAKE_EARLY)) < 1
    s.ensure(due + 5, True)                       # tiny change: not re-registered
    assert len(fake["scheduled"]) == 1
    s.ensure(due, False)                          # turned off -> task removed
    assert fake["cleared"] == 1 and s.scheduled is None


def test_only_sleeps_when_the_app_woke_the_pc(fake):
    s = sl.Sleeper()
    s.scheduled = time.time() - 300
    s.resumed_at = None                           # PC was on already (you were using it)
    said = []
    s.after_shift(PLAN, lambda: False, lambda t, lvl="INFO": said.append(t), lambda e: None)
    assert fake["sleep"] == 0 and "already using" in said[0]
    s.note_resume(s.scheduled + 20)               # resumed right at our wake time
    assert s.woke_by_us()
    s.note_resume(s.scheduled + 3 * 3600)         # resumed hours later (by you)
    assert not s.woke_by_us()


def test_still_knows_it_woke_the_pc_after_the_task_moves(fake):
    # the real bug: the shift starts, the wake task moves to the NEXT shift, and the check
    # after the shift must still know that our task woke the PC
    s = sl.Sleeper()
    s.ensure(time.time() + 3600, True)            # wake task for this shift
    s.note_resume(s.scheduled + 25)               # Windows woke the PC with it
    s.ensure(time.time() + 12 * 3600, True)       # shift started -> task moved to tomorrow
    assert s.scheduled > time.time() + 11 * 3600
    assert s.woke_by_us()


def test_stays_on_if_someone_used_it_recently(fake, monkeypatch):
    monkeypatch.setattr(sl, "idle_seconds", lambda: 120)       # input 2 min ago
    said, _ = run(sl.Sleeper(), PLAN, 120)
    assert fake["sleep"] == 0 and "stays on" in said[0]


def test_stays_on_while_a_job_is_queued(fake, monkeypatch):
    monkeypatch.setattr(sl, "idle_seconds", lambda: 3600)
    said, _ = run(sl.Sleeper(), PLAN, 3600, busy=True)
    assert fake["sleep"] == 0 and "job" in said[0]


def test_input_during_the_countdown_cancels(fake, monkeypatch):
    seq = iter([3600, 0, 0, 0])                                # idle, then someone moves the mouse
    monkeypatch.setattr(sl, "idle_seconds", lambda: next(seq, 0))
    said, events = run(sl.Sleeper(), PLAN, 3600)
    assert fake["sleep"] == 0 and {"type": "sleep_cancelled"} in events


def test_cancel_button(fake, monkeypatch):
    monkeypatch.setattr(sl, "idle_seconds", lambda: 3600)
    s = sl.Sleeper()
    orig = sl.time.sleep

    def tick(_):
        s.cancelled = True                                     # user pressed Cancel
    monkeypatch.setattr(sl.time, "sleep", tick)
    _, events = run(s, PLAN, 3600)
    assert fake["sleep"] == 0 and {"type": "sleep_cancelled"} in events


def test_sleeps_when_idle_and_nothing_running(fake, monkeypatch):
    clock = {"t": 1000.0}
    monkeypatch.setattr(sl.time, "time", lambda: clock["t"])

    def advance(sec):
        clock["t"] += sec
    monkeypatch.setattr(sl.time, "sleep", advance)
    monkeypatch.setattr(sl, "idle_seconds", lambda: 3600 + clock["t"])
    _, events = run(sl.Sleeper(), PLAN, 3600)
    assert fake["sleep"] == 1 and {"type": "sleep_now"} in events


def test_the_wake_up_itself_does_not_count_as_someone_using_the_pc(fake, monkeypatch):
    # the real case: woke 06:58:34, Windows logged "input" at the wake, the check at 07:07
    # saw input 8 min ago and stayed on
    clock = {"t": 100000.0}
    monkeypatch.setattr(sl.time, "time", lambda: clock["t"])
    monkeypatch.setattr(sl.time, "sleep", lambda sec: clock.__setitem__("t", clock["t"] + sec))
    wake_input = clock["t"] - 8 * 60 - 20                    # the "input" right at the wake
    monkeypatch.setattr(sl, "idle_seconds", lambda: clock["t"] - wake_input)
    s = sl.Sleeper()
    s.scheduled = wake_input - 30
    s.note_resume(wake_input - 5)                            # our task woke the PC
    _, events = run(s, PLAN, 0)
    assert fake["sleep"] == 1 and {"type": "sleep_now"} in events


def test_real_use_after_the_wake_still_keeps_it_on(fake, monkeypatch):
    clock = {"t": 100000.0}
    monkeypatch.setattr(sl.time, "time", lambda: clock["t"])
    s = sl.Sleeper()
    s.scheduled = clock["t"] - 20 * 60
    s.note_resume(clock["t"] - 20 * 60)
    monkeypatch.setattr(sl, "idle_seconds", lambda: 4 * 60)  # you moved the mouse 4 min ago
    said, _ = run(s, PLAN, 0)
    assert fake["sleep"] == 0 and "stays on" in said[0]


def test_always_sleep_setting_ignores_people_but_not_jobs(fake, monkeypatch):
    monkeypatch.setattr(sl, "idle_seconds", lambda: 5)          # someone is using the PC right now
    forced = {**PLAN, "force": True}
    said, _ = run(sl.Sleeper(), forced, 5)
    assert fake["sleep"] == 1 and "Cancel" in said[0]
    said, _ = run(sl.Sleeper(), forced, 5, busy=True)
    assert fake["sleep"] == 1 and "job" in said[0]              # still never with a job running


@pytest.mark.parametrize("value,allowed", [("0x00000000", False), ("0x00000001", True),
                                           ("0x00000002", False)])   # 2 = "Important wake timers only"
def test_wake_timers_only_count_when_fully_enabled(monkeypatch, value, allowed):
    out = f"    Current AC Power Setting Index: {value}\n    Current DC Power Setting Index: 0x00000001\n"
    monkeypatch.setattr(sl.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": out})())
    assert sl.wake_timers_allowed() is allowed


def test_wake_logging_says_set_woke_and_missed(monkeypatch):
    said = []
    monkeypatch.setattr(sl, "schedule_wake", lambda when: True)
    monkeypatch.setattr(sl, "clear_wake", lambda: None)
    s = sl.Sleeper()
    s.log = lambda text, level="INFO": said.append((level, text))
    now = time.time()
    s.ensure(now + 3 * 3600, True)
    assert said[-1][1].startswith("Wake-up set: Windows wakes the PC at")
    s.ensure(now + 3 * 3600 + 5, True)                # same time: not logged again
    assert len(said) == 1
    s.note_resume(s.scheduled + 30)                  # our wake-up woke it
    assert "woke for the scheduled wake-up" in said[-1][1]
    s.note_resume(s.scheduled + 2 * 3600)            # PC slept right through it
    assert said[-1][0] == "WARN" and "never woke it" in said[-1][1]
    s.scheduled = None
    s.note_resume(now)                               # you woke it, nothing was set
    assert "no wake-up was set" in said[-1][1]


def test_wake_logging_warns_once_when_the_task_cant_be_set(monkeypatch):
    said = []
    monkeypatch.setattr(sl, "schedule_wake", lambda when: False)
    s = sl.Sleeper()
    s.log = lambda text, level="INFO": said.append((level, text))
    t = time.time() + 3 * 3600
    s.ensure(t, True)
    s.ensure(t, True)
    assert len(said) == 1 and said[0][0] == "WARN" and "couldn't set" in said[0][1]
